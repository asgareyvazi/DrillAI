"""Scoped draft architecture revisions linked to declared sections and capacity runs.

Revisioned declared physical geometry and the legacy single-flow-path model share one artifact.
Neither model is an approval workflow, cement design, or an operational authorization.
"""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from drillai.api.deps import AuthContext, get_db, require
from drillai.api.routers.engineering_products import _artifact_json, _audit, _version_json
from drillai.api.serializers import engine_run_out
from drillai.core.clock import utc_now
from drillai.core.errors import Conflict, ValidationFailed
from drillai.core.idempotency import complete, replay_or_reserve
from drillai.core.serialization import content_hash
from drillai.db.models import Artifact, ArtifactVersion, EngineRun, WellSection
from drillai.documents.scope import DocumentScope, DocumentScopeResolver
from drillai.engineering.architecture import (
    SectionLink,
    _fresh,
    _get,
    _material,
    _source_record,
    _sqlite_write_lock,
)
from drillai.engines.fluids import CapacityEngineInput
from drillai.engines.multi_annulus import PhysicalCapacityInput
from drillai.engines.registry import load_default_engines
from drillai.engines.service import execute_engine
from drillai.security.actions import authorize
from drillai.security.rbac import require_permissions

router = APIRouter(tags=["well-architecture"])


class ArchitectureData(BaseModel):
    model_config = ConfigDict(extra="forbid")
    capacity_inputs: CapacityEngineInput | None = None
    physical_inputs: PhysicalCapacityInput | None = None
    section_links: list[SectionLink] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def exactly_one_model(self) -> ArchitectureData:
        if (self.capacity_inputs is None) == (self.physical_inputs is None):
            raise ValueError("select exactly one architecture geometry model")
        return self


class ArchitectureCreate(ArchitectureData):
    title: str = Field(min_length=1, max_length=300)
    wellbore_id: str = Field(min_length=1, max_length=64)


class ArchitectureRevision(ArchitectureData):
    expected_current_version: int = Field(ge=1)
    change_reason: str = Field(min_length=1, max_length=2000)


async def _snapshot(session: AsyncSession, org: str, well_id: str, wellbore: str, data: ArchitectureData) -> dict[str, Any]:
    physical = data.physical_inputs is not None
    model = data.physical_inputs if physical else data.capacity_inputs
    assert model is not None
    inputs = model.model_dump(mode="json", exclude_none=True)
    elements = inputs["components" if physical else "elements"]
    if len(elements) > 200:
        raise ValidationFailed("architecture supports at most 200 elements")
    load_default_engines().execute("wellbore.multi_annulus_capacity" if physical else "wellbore.capacity", inputs)
    indexes: set[int] = set()
    snapshots = []
    for link in sorted(data.section_links, key=lambda item: (item.section_id, item.element_index)):
        if link.element_index in indexes or link.element_index >= len(elements):
            raise ValidationFailed("section links must identify distinct existing elements")
        indexes.add(link.element_index)
        await _sqlite_write_lock(session, WellSection, org, link.section_id)
        section = (await session.execute(select(WellSection).where(
            WellSection.org_id == org, WellSection.wellbore_id == wellbore, WellSection.id == link.section_id,
        ).with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()
        if section is None:
            raise ValidationFailed("linked section is not in the selected wellbore")
        material = _material(section, link)
        element = elements[link.element_index]
        allowed = {"hole", "open_hole"} if link.kind == "hole" else {"casing", "liner"}
        if element["kind"] not in allowed or any(v is None or element.get(k) != v for k, v in material["values"].items()):
            raise ValidationFailed("linked geometry must match current declared section values; refresh or unlink it")
        snapshots.append(await _source_record(session, org, well_id, wellbore, section, link))
    return {"physical_inputs" if physical else "capacity_inputs": inputs, "section_links": snapshots}


async def _response(session: AsyncSession, org: str, artifact: Artifact, version: ArtifactVersion) -> dict[str, Any]:
    changed = await _fresh(session, org, artifact, version)
    runs = (await session.execute(select(EngineRun).where(
        EngineRun.org_id == org, EngineRun.well_id == artifact.well_id, EngineRun.wellbore_id == artifact.wellbore_id,
        EngineRun.input_source_kind == "well_architecture_revision", EngineRun.input_source_id == version.id,
    ).order_by(EngineRun.created_at.desc()))).scalars().all()
    return {"artifact": _artifact_json(artifact), "version": _version_json(version), "changed_sources": changed,
            "is_current_revision": version.version == artifact.current_version,
            "runs": [engine_run_out(run) for run in runs]}


@router.get("/wells/{well_id}/well-architectures")
async def list_architectures(well_id: str, wellbore_id: str, session: Annotated[AsyncSession, Depends(get_db)],
                             auth: Annotated[AuthContext, Depends(require("artifact.read"))]):
    require_permissions(auth.principal, "well.read")
    authorize(auth.principal, "artifact.read", context={"well_id": well_id})
    await DocumentScopeResolver(session, org_id=auth.org_id or "").resolve(DocumentScope(well_id=well_id, wellbore_id=wellbore_id))
    artifacts = (await session.execute(select(Artifact).where(
        Artifact.org_id == (auth.org_id or ""), Artifact.well_id == well_id, Artifact.wellbore_id == wellbore_id,
        Artifact.kind == "well_architecture",
    ).order_by(Artifact.updated_at.desc()))).scalars().all()
    items = []
    for artifact in artifacts:
        _, version = await _get(session, auth.org_id or "", artifact.id)
        items.append(await _response(session, auth.org_id or "", artifact, version))
    return {"items": items, "total": len(items)}


@router.get("/well-architectures/{artifact_id}/revisions/{version_id}")
async def read_revision(artifact_id: str, version_id: str, session: Annotated[AsyncSession, Depends(get_db)],
                        auth: Annotated[AuthContext, Depends(require("artifact.read"))]):
    require_permissions(auth.principal, "well.read")
    artifact, version = await _get(session, auth.org_id or "", artifact_id, version_id)
    authorize(auth.principal, "artifact.read", context={"well_id": artifact.well_id, "artifact_id": artifact.id})
    return await _response(session, auth.org_id or "", artifact, version)


@router.get("/well-architectures/{artifact_id}/revisions")
async def list_revisions(artifact_id: str, session: Annotated[AsyncSession, Depends(get_db)],
                         auth: Annotated[AuthContext, Depends(require("artifact.read"))]):
    require_permissions(auth.principal, "well.read")
    org = auth.org_id or ""
    artifact, _ = await _get(session, org, artifact_id)
    authorize(auth.principal, "artifact.read", context={"well_id": artifact.well_id, "artifact_id": artifact.id})
    versions = (await session.execute(select(ArtifactVersion).where(
        ArtifactVersion.org_id == org, ArtifactVersion.artifact_id == artifact.id,
    ).order_by(ArtifactVersion.version.desc()).limit(200))).scalars().all()
    items = []
    for candidate in versions:
        _, version = await _get(session, org, artifact.id, candidate.id)
        items.append(await _response(session, org, artifact, version))
    return {"items": items, "total": len(items), "limit": 200}


@router.post("/wells/{well_id}/well-architectures", status_code=201)
async def create_architecture(well_id: str, payload: ArchitectureCreate, request: Request,
                              session: Annotated[AsyncSession, Depends(get_db)],
                              auth: Annotated[AuthContext, Depends(require("artifact.draft"))],
                              idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=160)] = None):
    require_permissions(auth.principal, "well.read")
    authorize(auth.principal, "artifact.draft", context={"well_id": well_id})
    title = payload.title.strip()
    if not title:
        raise ValidationFailed("architecture title is required")
    org = auth.org_id or ""
    scope = await DocumentScopeResolver(session, org_id=org).resolve(DocumentScope(well_id=well_id, wellbore_id=payload.wellbore_id))
    replay_scope = f"well_architecture.create:{well_id}"
    replay = await replay_or_reserve(session, org_id=org, key=idempotency_key, scope=replay_scope, payload=payload.model_dump(mode="json"))
    if replay is not None:
        return replay
    body = await _snapshot(session, org, well_id, payload.wellbore_id, payload)
    now = utc_now()
    artifact = Artifact(org_id=org, project_id=scope.project_id, well_id=well_id, wellbore_id=payload.wellbore_id,
                        kind="well_architecture", title=title, status="draft", current_version=1,
                        owner=auth.principal.id, domain_pack="drilling_engineering", tags=[], is_template=False, is_demo_fixture=False)
    session.add(artifact)
    await session.flush()
    version = ArtifactVersion(org_id=org, artifact_id=artifact.id, version=1, state="draft", schema_key="well_architecture",
                              schema_version=2, payload=body, authored_by=auth.principal.id, authored_at=now,
                              change_reason="Initial draft", content_hash=content_hash(body), validation_summary={}, engine_run_ids=[])
    session.add(version)
    await session.flush()
    await _audit(session, request, auth, action="artifact.draft", permission="artifact.draft", artifact=artifact, version=version)
    result = await _response(session, org, artifact, version)
    await complete(session, org_id=org, key=idempotency_key, scope=replay_scope, response=result)
    return result


@router.post("/well-architectures/{artifact_id}/revisions", status_code=201)
async def revise_architecture(artifact_id: str, payload: ArchitectureRevision, request: Request,
                              session: Annotated[AsyncSession, Depends(get_db)],
                              auth: Annotated[AuthContext, Depends(require("artifact.draft"))],
                              idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=160)] = None):
    require_permissions(auth.principal, "well.read")
    authorize(auth.principal, "artifact.draft", context={"artifact_id": artifact_id})
    org = auth.org_id or ""
    replay_scope = f"well_architecture.revise:{artifact_id}"
    replay = await replay_or_reserve(session, org_id=org, key=idempotency_key, scope=replay_scope, payload=payload.model_dump(mode="json"))
    if replay is not None:
        return replay
    artifact, current = await _get(session, org, artifact_id, lock=True)
    if artifact.current_version != payload.expected_current_version:
        raise Conflict("architecture changed since it was read")
    if artifact.status != "draft" or current.state not in {"draft", "superseded"}:
        raise Conflict("only draft architecture revisions may be revised")
    if not payload.change_reason.strip():
        raise ValidationFailed("a change reason is required")
    body = await _snapshot(session, org, artifact.well_id or "", artifact.wellbore_id or "", payload)
    now = utc_now()
    next_version = current.version + 1
    cas = await session.execute(update(Artifact).where(Artifact.id == artifact.id, Artifact.org_id == org,
        Artifact.current_version == payload.expected_current_version).values(current_version=next_version, updated_at=now).execution_options(synchronize_session=False))
    if cas.rowcount != 1:
        raise Conflict("another author created an architecture revision first")
    artifact.current_version = next_version
    current.state = "superseded"
    version = ArtifactVersion(org_id=org, artifact_id=artifact.id, version=next_version, state="draft", schema_key="well_architecture",
        schema_version=2, payload=body, authored_by=auth.principal.id, authored_at=now, change_reason=payload.change_reason.strip(),
        supersedes_version_id=current.id, content_hash=content_hash(body), validation_summary={}, engine_run_ids=[])
    session.add(version)
    await session.flush()
    await _audit(session, request, auth, action="artifact.draft", permission="artifact.draft", artifact=artifact, version=version)
    result = await _response(session, org, artifact, version)
    await complete(session, org_id=org, key=idempotency_key, scope=replay_scope, response=result)
    return result


@router.post("/well-architectures/{artifact_id}/revisions/{version_id}/calculate", status_code=201)
async def calculate_revision(artifact_id: str, version_id: str, request: Request,
                             session: Annotated[AsyncSession, Depends(get_db)],
                             auth: Annotated[AuthContext, Depends(require("artifact.draft"))],
                             idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=160)] = None):
    require_permissions(auth.principal, "well.read")
    authorize(auth.principal, "engine.run", required_permission="engine.run")
    org = auth.org_id or ""
    replay_scope = f"well_architecture.calculate:{artifact_id}:{version_id}"
    replay = await replay_or_reserve(session, org_id=org, key=idempotency_key, scope=replay_scope, payload={})
    if replay is not None:
        return replay
    artifact, version = await _get(session, org, artifact_id, version_id, lock=True)
    if artifact.current_version != version.version or version.state != "draft":
        raise Conflict("calculate only the current draft architecture revision")
    changed = await _fresh(session, org, artifact, version, lock=True)
    if changed:
        raise Conflict("linked section sources changed; create a refreshed revision before calculation", details={"changed_sources": changed})
    physical = "physical_inputs" in version.payload
    execution = await execute_engine(session, engine_key="wellbore.multi_annulus_capacity" if physical else "wellbore.capacity",
        inputs=version.payload["physical_inputs" if physical else "capacity_inputs"],
        org_id=org, subject_kind="well", subject_id=artifact.well_id, project_id=artifact.project_id,
        well_id=artifact.well_id, wellbore_id=artifact.wellbore_id, input_source_kind="well_architecture_revision",
        input_source_id=version.id, triggered_by="api", triggered_by_id=auth.principal.id)
    await _audit(session, request, auth, action="engine.run", permission="engine.run", artifact=artifact, version=version,
                 details={"engine_run_id": execution.engine_run_id})
    result = execution.to_payload()
    await complete(session, org_id=org, key=idempotency_key, scope=replay_scope, response=result)
    return result
