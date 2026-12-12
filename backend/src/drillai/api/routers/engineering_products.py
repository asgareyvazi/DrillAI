"""Tenant-scoped authoring, review, decision and export for structured engineering products."""

from __future__ import annotations

import hashlib
import json
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from drillai.api.deps import AuthContext, get_db, require
from drillai.api.serializers import engine_run_out
from drillai.core.audit import record_audit
from drillai.core.clock import utc_now
from drillai.core.errors import Conflict, ValidationFailed
from drillai.core.idempotency import complete, replay_or_reserve
from drillai.db.models import ApprovalRequest, Artifact, ArtifactVersion, EngineRun, Trajectory, WellSection
from drillai.documents.scope import DocumentScope, DocumentScopeResolver
from drillai.engineering.capacity_scenario import (
    capacity_input_basis_hash,
    declared_hole_intervals,
    generated_capacity_basis,
    legacy_generated_capacity_basis,
)
from drillai.engineering.exports import product_export_payload, render_product_json, render_product_markdown
from drillai.engineering.products import ProductPayloadError, parse_product_payload
from drillai.engineering.service import EngineeringProductService
from drillai.engineering.well_design import (
    REQUIRED_DESIGN_BASIS,
    declared_program_section,
    load_design_sources,
    make_snapshot,
    missing_design_basis,
    section_design_basis,
    trajectory_basis,
    unresolved_design_basis,
)
from drillai.engines.service import execute_engine
from drillai.security.actions import authorize
from drillai.security.rbac import require_permissions

router = APIRouter(tags=["engineering-products"])


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class EngineeringProductCreate(_StrictModel):
    kind: Literal["program", "procedure"]
    title: str = Field(min_length=1, max_length=300)
    code: str | None = Field(default=None, max_length=120)
    project_id: str | None = Field(default=None, max_length=64)
    wellbore_id: str | None = Field(default=None, max_length=64)
    section_id: str | None = Field(default=None, max_length=64)
    operation_id: str | None = Field(default=None, max_length=64)
    payload: dict[str, Any]
    linked_program_version_id: str | None = Field(default=None, max_length=64)


class CapacityDraftRequest(_StrictModel):
    """Explicitly declared contiguous, unlined sections and a uniform-string scenario."""

    title: str = Field(min_length=1, max_length=300)
    code: str | None = Field(default=None, max_length=120)
    project_id: str | None = Field(default=None, max_length=64)
    wellbore_id: str = Field(min_length=1, max_length=64)
    payload: dict[str, Any]
    string_od_m: float = Field(gt=0, allow_inf_nan=False)
    string_id_m: float = Field(gt=0, allow_inf_nan=False)


class WellDesignDraftRequest(_StrictModel):
    title: str = Field(min_length=1, max_length=300)
    code: str | None = Field(default=None, max_length=120)
    project_id: str | None = Field(default=None, max_length=64)
    wellbore_id: str = Field(min_length=1, max_length=64)
    trajectory_id: str | None = Field(default=None, max_length=64)
    architecture_id: str | None = Field(default=None, max_length=64)
    architecture_run_id: str | None = Field(default=None, max_length=64)


class CapacityScenarioDimensions(_StrictModel):
    string_od_m: float = Field(gt=0, allow_inf_nan=False)
    string_id_m: float = Field(gt=0, allow_inf_nan=False)


class EngineeringProductRevision(_StrictModel):
    expected_current_version: int = Field(ge=1)
    change_reason: str = Field(min_length=1, max_length=2000)
    payload: dict[str, Any]
    linked_program_version_id: str | None = Field(default=None, max_length=64)
    capacity_scenario: CapacityScenarioDimensions | None = None
    refresh_well_design: bool = False
    architecture_id: str | None = Field(default=None, max_length=64)
    architecture_run_id: str | None = Field(default=None, max_length=64)


class SourceDecision(_StrictModel):
    expected_current_version: int = Field(ge=1)
    section_id: str = Field(min_length=1, max_length=64)
    field: Literal["hole_diameter", "planned_md_from", "planned_md_to", "mud_density_min", "mud_density_max"]
    decision: Literal["observation", "master", "replacement", "unresolved"]
    reason: str = Field(min_length=1, max_length=2000)
    expected_master_value_si: float | None = Field(allow_inf_nan=False)
    observation_index: int | None = Field(default=None, ge=0, le=9)
    replacement_value: float | None = Field(default=None, allow_inf_nan=False)
    replacement_unit: str | None = Field(default=None, max_length=40)


class EngineeringProductReview(_StrictModel):
    notes: str = Field(min_length=1, max_length=4000)


class EngineeringProductWithdrawal(_StrictModel):
    reason: str = Field(min_length=1, max_length=4000)


class EngineeringProductDecision(_StrictModel):
    approval_id: str = Field(min_length=1, max_length=64)
    decision: Literal["approved", "rejected"]
    note: str = Field(min_length=1, max_length=4000)


def _service(session: AsyncSession, auth: AuthContext) -> EngineeringProductService:
    return EngineeringProductService(session, auth.org_id or "")


def _parse_payload(kind: str, payload: dict[str, Any]):
    try:
        return parse_product_payload(kind, payload)
    except ProductPayloadError as exc:
        raise ValidationFailed(str(exc), details={"issues": exc.issues}) from exc


def _artifact_json(artifact: Artifact) -> dict[str, Any]:
    return {
        "id": artifact.id,
        "org_id": artifact.org_id,
        "kind": artifact.kind,
        "title": artifact.title,
        "code": artifact.code,
        "status": artifact.status,
        "current_version": artifact.current_version,
        "owner": artifact.owner,
        "project_id": artifact.project_id,
        "well_id": artifact.well_id,
        "wellbore_id": artifact.wellbore_id,
        "section_id": artifact.section_id,
        "operation_id": artifact.operation_id,
        "domain_pack": artifact.domain_pack,
        "created_at": artifact.created_at.isoformat() if artifact.created_at else None,
        "updated_at": artifact.updated_at.isoformat() if artifact.updated_at else None,
    }


def _version_json(version: ArtifactVersion) -> dict[str, Any]:
    return {
        "id": version.id,
        "artifact_id": version.artifact_id,
        "version": version.version,
        "state": version.state,
        "schema_key": version.schema_key,
        "schema_version": version.schema_version,
        "payload": version.payload or {},
        "authored_by": version.authored_by,
        "authored_at": version.authored_at.isoformat() if version.authored_at else None,
        "reviewed_by": version.reviewed_by,
        "reviewed_at": version.reviewed_at.isoformat() if version.reviewed_at else None,
        "approved_by": version.approved_by,
        "approved_at": version.approved_at.isoformat() if version.approved_at else None,
        "approval_request_id": version.approval_request_id,
        "change_reason": version.change_reason,
        "supersedes_version_id": version.supersedes_version_id,
        "content_hash": version.content_hash,
        "validation_summary": version.validation_summary or {},
        "engine_run_ids": version.engine_run_ids or [],
        "created_at": version.created_at.isoformat() if version.created_at else None,
    }


def _approval_json(approval: ApprovalRequest) -> dict[str, Any]:
    return {
        "id": approval.id,
        "kind": approval.kind,
        "subject_kind": approval.subject_kind,
        "subject_id": approval.subject_id,
        "status": approval.status,
        "title": approval.title,
        "required_role": approval.required_role,
        "requested_by": approval.requested_by,
        "requested_at": approval.requested_at.isoformat() if approval.requested_at else None,
        "request_payload": approval.request_payload or {},
        "decided_by": approval.decided_by,
        "decided_at": approval.decided_at.isoformat() if approval.decided_at else None,
        "decision_note": approval.decision_note,
    }


async def _audit(
    session: AsyncSession,
    request: Request,
    auth: AuthContext,
    *,
    action: str,
    permission: str,
    artifact: Artifact,
    version: ArtifactVersion | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    await record_audit(
        session,
        org_id=auth.org_id or "",
        principal=auth.principal,
        action=action,
        resource_kind="engineering_artifact_version" if version else "engineering_artifact",
        resource_id=version.id if version else artifact.id,
        permission=permission,
        request_id=getattr(request.state, "request_id", None),
        project_id=artifact.project_id,
        well_id=artifact.well_id,
        before=before,
        after=after,
        details={
            "artifact_id": artifact.id,
            "version_id": version.id if version else None,
            **(details or {}),
        },
    )


@router.get(
    "/wells/{well_id}/engineering-products", summary="List versioned programs and procedures for a well"
)
async def list_engineering_products(
    well_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("artifact.read"))],
    kind: Literal["program", "procedure"] | None = Query(default=None),
) -> dict[str, Any]:
    authorize(auth.principal, "artifact.read", context={"well_id": well_id})
    rows = await _service(session, auth).list_for_well(well_id, kind=kind)
    return {
        "items": [
            {
                "artifact": _artifact_json(artifact),
                "current_version": _version_json(version) if version else None,
            }
            for artifact, version in rows
        ],
        "total": len(rows),
    }


@router.post(
    "/wells/{well_id}/engineering-products",
    summary="Create a structured, scoped drilling-program or controlled-procedure draft",
    status_code=201,
)
async def create_engineering_product(
    well_id: str,
    payload: EngineeringProductCreate,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("artifact.draft"))],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=160)] = None,
) -> dict[str, Any]:
    authorize(auth.principal, "artifact.draft", context={"well_id": well_id, "kind": payload.kind})
    product_model = _parse_payload(payload.kind, payload.payload)
    org_id = auth.org_id or ""
    replay_scope = f"engineering_product.create:{well_id}"
    request_body = payload.model_dump(mode="json")
    replay = await replay_or_reserve(
        session,
        org_id=org_id,
        key=idempotency_key,
        scope=replay_scope,
        payload=request_body,
    )
    if replay is not None:
        return replay

    artifact, version = await _service(session, auth).create(
        kind=payload.kind,
        title=payload.title,
        code=payload.code,
        scope=DocumentScope(
            project_id=payload.project_id,
            well_id=well_id,
            wellbore_id=payload.wellbore_id,
            section_id=payload.section_id,
            operation_id=payload.operation_id,
        ),
        payload_model=product_model,
        linked_program_version_id=payload.linked_program_version_id,
        actor_id=auth.principal.id,
    )
    response = {"artifact": _artifact_json(artifact), "version": _version_json(version)}
    await _audit(
        session,
        request,
        auth,
        action="artifact.draft",
        permission="artifact.draft",
        artifact=artifact,
        version=version,
        after={"state": version.state, "content_hash": version.content_hash},
        details={
            "operation": "create",
            "schema_key": version.schema_key,
            "schema_version": version.schema_version,
        },
    )
    await complete(session, org_id=org_id, key=idempotency_key, scope=replay_scope, response=response)
    return response


async def _calculate_program_capacity(
    session: AsyncSession,
    auth: AuthContext,
    model: Any,
    holes: list[dict[str, Any]],
    scope: DocumentScope,
    string_od_m: float,
    string_id_m: float,
    *,
    replace_basis: list[dict[str, Any]] | None = None,
) -> tuple[Any, Any]:
    if string_id_m >= string_od_m or any(string_od_m >= hole["od_si"] for hole in holes):
        raise ValidationFailed(
            "declared string ID must be smaller than OD, and OD smaller than every hole diameter"
        )
    bottom = holes[-1]["to_depth_si"]
    execution = await execute_engine(
        session,
        engine_key="wellbore.capacity",
        org_id=auth.org_id or "",
        subject_kind="well",
        subject_id=scope.well_id,
        project_id=scope.project_id,
        well_id=scope.well_id,
        wellbore_id=scope.wellbore_id,
        section_id=scope.section_id,
        input_source_kind="program_capacity_scenario",
        input_source_id=capacity_input_basis_hash(model.model_dump(mode="json")),
        triggered_by="api",
        triggered_by_id=auth.principal.id,
        inputs={
            "current_depth_si": bottom,
            "elements": [
                *holes,
                {
                    "kind": "drillpipe",
                    "from_depth_si": 0,
                    "to_depth_si": bottom,
                    "od_si": string_od_m,
                    "id_si": string_id_m,
                },
            ],
        },
    )
    if not execution.is_feasible or not execution.engine_run_id:
        raise ValidationFailed("capacity scenario did not produce a feasible persisted result")
    body = model.model_dump(mode="json")
    if replace_basis:
        body["design_basis"] = [item for item in body["design_basis"] if item not in replace_basis]
    body["design_basis"].append(
        generated_capacity_basis(len(holes), execution.outputs, execution.engine_run_id)
    )
    return _parse_payload("program", body), execution


@router.post(
    "/wells/{well_id}/engineering-products/generate-capacity-draft",
    summary="Create a limited declared-section capacity-backed program draft",
    status_code=201,
)
async def generate_capacity_program_draft(
    well_id: str,
    payload: CapacityDraftRequest,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("artifact.draft"))],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=160)] = None,
) -> dict[str, Any]:
    """Generate one deterministic scenario from declared inputs; never approve or infer missing data."""
    authorize(auth.principal, "artifact.draft", context={"well_id": well_id, "kind": "program"})
    authorize(auth.principal, "engine.run", required_permission="engine.run")
    model = _parse_payload("program", payload.payload)
    holes = declared_hole_intervals(model.model_dump(mode="json"))
    if payload.string_id_m >= payload.string_od_m or any(
        payload.string_od_m >= hole["od_si"] for hole in holes
    ):
        raise ValidationFailed(
            "declared string ID must be smaller than OD, and OD smaller than every hole diameter"
        )
    org_id = auth.org_id or ""
    resolver = DocumentScopeResolver(session, org_id=org_id)
    # Every section is checked against the requested wellbore before an engine run is persisted.
    for hole in holes:
        await resolver.resolve(
            DocumentScope(
                project_id=payload.project_id,
                well_id=well_id,
                wellbore_id=payload.wellbore_id,
                section_id=hole["name"],
            )
        )
    section_scope = holes[0]["name"] if len(holes) == 1 else None
    scope = await resolver.resolve(
        DocumentScope(
            project_id=payload.project_id,
            well_id=well_id,
            wellbore_id=payload.wellbore_id,
            section_id=section_scope,
        )
    )
    replay_scope = f"engineering_product.generate_capacity:{well_id}"
    replay = await replay_or_reserve(
        session,
        org_id=org_id,
        key=idempotency_key,
        scope=replay_scope,
        payload=payload.model_dump(mode="json"),
    )
    if replay is not None:
        return replay
    generated, execution = await _calculate_program_capacity(
        session,
        auth,
        model,
        holes,
        scope,
        payload.string_od_m,
        payload.string_id_m,
    )
    artifact, version = await _service(session, auth).create(
        kind="program",
        title=payload.title,
        code=payload.code,
        scope=DocumentScope(
            project_id=scope.project_id,
            well_id=scope.well_id,
            wellbore_id=scope.wellbore_id,
            section_id=scope.section_id,
        ),
        payload_model=generated,
        linked_program_version_id=None,
        actor_id=auth.principal.id,
    )
    await _audit(
        session,
        request,
        auth,
        action="artifact.draft",
        permission="artifact.draft",
        artifact=artifact,
        version=version,
        after={"state": version.state, "content_hash": version.content_hash},
        details={"operation": "generate_capacity_draft", "engine_run_id": execution.engine_run_id},
    )
    response = {
        "artifact": _artifact_json(artifact),
        "version": _version_json(version),
        "calculation": execution.to_payload(),
        "limitations": [
            "Declared unlined hole sections and a uniform drillpipe; no casing, BHA, pumps, washout or field verification. This is not a full well design."
        ],
    }
    await complete(session, org_id=org_id, key=idempotency_key, scope=replay_scope, response=response)
    return response


@router.post(
    "/wells/{well_id}/engineering-products/generate-well-design-draft",
    summary="Create an incomplete program from declared section and optional planned-trajectory sources",
    status_code=201,
)
async def generate_well_design_program_draft(
    well_id: str,
    payload: WellDesignDraftRequest,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("artifact.draft"))],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=160)] = None,
) -> dict[str, Any]:
    authorize(auth.principal, "artifact.draft", context={"well_id": well_id, "kind": "program"})
    require_permissions(auth.principal, "well.read")
    if payload.trajectory_id:
        authorize(
            auth.principal,
            "survey.read",
            context={"well_id": well_id, "trajectory_id": payload.trajectory_id},
        )
        require_permissions(auth.principal, "engine.read")
    org_id = auth.org_id or ""
    scope = await DocumentScopeResolver(session, org_id=org_id).resolve(
        DocumentScope(
            project_id=payload.project_id,
            well_id=well_id,
            wellbore_id=payload.wellbore_id,
        )
    )
    replay_scope = f"engineering_product.generate_well_design:{well_id}"
    replay = await replay_or_reserve(
        session,
        org_id=org_id,
        key=idempotency_key,
        scope=replay_scope,
        payload=payload.model_dump(mode="json"),
    )
    if replay is not None:
        return replay
    sections, trajectory, run = await load_design_sources(
        session, org_id, scope.wellbore_id or "", payload.trajectory_id
    )
    service = _service(session, auth)
    if run:
        service._verify_engine_content(run)
    basis: list[dict[str, Any]] = [
        {
            "topic": "declared_well_design_basis",
            "statement": "Section geometry and mud-density bounds are copied from the identified well-section master data; they are not verified field measurements.",
            "basis": "assumption",
            "reason": "Declared master data require independent engineering review and source verification.",
        }
    ]
    snapshot = make_snapshot(scope.wellbore_id or "", sections, trajectory, run)
    basis.extend(section_design_basis(item) for item in snapshot["section_details"])
    if trajectory and run:
        basis.append(trajectory_basis(trajectory, run))
    basis.extend(
        unresolved_design_basis(item)
        for item in REQUIRED_DESIGN_BASIS
        if item != "trajectory" or not trajectory
    )
    architecture_snapshot = None
    if bool(payload.architecture_id) != bool(payload.architecture_run_id):
        raise ValidationFailed("architecture and capacity run must be selected together")
    if payload.architecture_id and payload.architecture_run_id:
        architecture_snapshot, capacity_basis = await _architecture_basis(
            session,
            auth,
            service,
            well_id,
            scope.wellbore_id or "",
            snapshot,
            payload.architecture_id,
            payload.architecture_run_id,
        )
        if make_snapshot(scope.wellbore_id or "", sections, trajectory, run) != snapshot:
            raise Conflict("well design sources changed while the program draft was being generated")
        basis.append(capacity_basis)
    body = {
        "design_snapshot": snapshot,
        "architecture_snapshot": architecture_snapshot,
        "sections": [declared_program_section(section, index) for index, section in enumerate(sections, 1)],
        "design_basis": basis,
    }
    artifact, version = await service.create(
        kind="program",
        title=payload.title,
        code=payload.code,
        scope=DocumentScope(
            project_id=scope.project_id, well_id=scope.well_id, wellbore_id=scope.wellbore_id
        ),
        payload_model=_parse_payload("program", body),
        linked_program_version_id=None,
        actor_id=auth.principal.id,
    )
    await _audit(
        session,
        request,
        auth,
        action="artifact.draft",
        permission="artifact.draft",
        artifact=artifact,
        version=version,
        after={"state": version.state, "content_hash": version.content_hash},
        details={"operation": "generate_well_design_draft", "trajectory_id": payload.trajectory_id},
    )
    response = {"artifact": _artifact_json(artifact), "version": _version_json(version)}
    await complete(session, org_id=org_id, key=idempotency_key, scope=replay_scope, response=response)
    return response


@router.get(
    "/engineering-products/{artifact_id}",
    summary="Read a tenant-scoped engineering product and current revision",
)
async def get_engineering_product(
    artifact_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("artifact.read"))],
) -> dict[str, Any]:
    authorize(auth.principal, "artifact.read", context={"artifact_id": artifact_id})
    service = _service(session, auth)
    artifact = await service.get(artifact_id)
    version = await service.get_current_version(artifact)
    linked_snapshot, linked_state = await service.linked_program_state(version)
    eligibility, eligibility_reason = await service.linked_program_eligibility(version)
    history = await service.approval_history_for_version(version)
    approval = history[0] if history else None
    return {
        "artifact": _artifact_json(artifact),
        "current_version": _version_json(version),
        "linked_program": linked_snapshot,
        "linked_program_current_state": linked_state,
        "linked_program_eligibility": eligibility,
        "linked_program_eligibility_reason": eligibility_reason,
        "approval_request": _approval_json(approval) if approval else None,
        "approval_history": [_approval_json(item) for item in history],
    }


@router.get("/engineering-products/{artifact_id}/versions", summary="List immutable revision history")
async def list_engineering_product_versions(
    artifact_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("artifact.read"))],
    limit: int = Query(default=100, ge=1, le=200),
) -> dict[str, Any]:
    authorize(auth.principal, "artifact.read", context={"artifact_id": artifact_id})
    service = _service(session, auth)
    artifact = await service.get(artifact_id)
    versions = await service.list_versions(artifact, limit=limit)
    return {"items": [_version_json(version) for version in versions], "total": len(versions)}


@router.get(
    "/engineering-products/{artifact_id}/versions/{version_id}", summary="Read one exact product revision"
)
async def get_engineering_product_version(
    artifact_id: str,
    version_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("artifact.read"))],
) -> dict[str, Any]:
    authorize(auth.principal, "artifact.read", context={"artifact_id": artifact_id, "version_id": version_id})
    service = _service(session, auth)
    artifact = await service.get(artifact_id)
    version = await service.get_version(artifact, version_id)
    linked_snapshot, linked_state = await service.linked_program_state(version)
    eligibility, eligibility_reason = await service.linked_program_eligibility(version)
    history = await service.approval_history_for_version(version)
    approval = history[0] if history else None
    design_current = None
    architecture_current = None
    topology_current = None
    if (version.payload or {}).get("topology_snapshot"):
        await service.verify_revision_integrity(artifact, version)
        topology_current = await service._topology_snapshot_current(artifact, version)
    if (version.payload or {}).get("architecture_snapshot"):
        architecture_current = await service._architecture_snapshot_current(artifact, version)
    if (version.payload or {}).get("design_snapshot"):
        await service.verify_revision_integrity(artifact, version)
        design_current = await service._well_design_snapshot_current(artifact, version)
    return {
        "artifact": _artifact_json(artifact),
        "version": _version_json(version),
        "well_design_current": design_current,
        "architecture_current": architecture_current,
        "topology_current": topology_current,
        "topology_changes": await service.topology_change_impact(artifact, version),
        "well_design_missing_basis": missing_design_basis(version.payload or {})
        if design_current is not None
        else [],
        "linked_program": linked_snapshot,
        "linked_program_current_state": linked_state,
        "linked_program_eligibility": eligibility,
        "linked_program_eligibility_reason": eligibility_reason,
        "approval_request": _approval_json(approval) if approval else None,
        "approval_history": [_approval_json(item) for item in history],
    }


@router.get(
    "/engineering-products/{artifact_id}/versions/{version_id}/capacity-scenarios",
    summary="Read verified capacity scenarios linked to an exact product revision",
)
async def product_capacity_scenarios(
    artifact_id: str,
    version_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("artifact.read", "engine.read"))],
) -> dict[str, Any]:
    authorize(auth.principal, "artifact.read", context={"artifact_id": artifact_id, "version_id": version_id})
    service = _service(session, auth)
    artifact = await service.get(artifact_id)
    version = await service.get_version(artifact, version_id)
    await service.verify_revision_integrity(artifact, version)
    runs = (
        (
            await session.execute(
                select(EngineRun)
                .where(
                    EngineRun.org_id == (auth.org_id or ""),
                    EngineRun.id.in_(version.engine_run_ids or []),
                    EngineRun.engine_key == "wellbore.capacity",
                    EngineRun.input_source_kind == "program_capacity_scenario",
                )
                .order_by(EngineRun.created_at, EngineRun.id)
            )
        )
        .scalars()
        .all()
    )
    return {
        "items": [
            {
                "run": engine_run_out(run),
                "input_basis_bound": bool(run.input_source_id),
                "geometry_matches_revision": service._capacity_scenario_matches_revision(
                    artifact, version, run
                ),
            }
            for run in runs
        ]
    }


async def _architecture_basis(
    session: AsyncSession,
    auth: AuthContext,
    service: EngineeringProductService,
    well_id: str,
    wellbore_id: str,
    design_snapshot: dict[str, Any],
    architecture_id: str,
    run_id: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Bind a verified current revision and exact persisted capacity run, never infer geometry."""
    require_permissions(auth.principal, "well.read", "artifact.read", "engine.read")
    authorize(auth.principal, "artifact.read", context={"well_id": well_id, "artifact_id": architecture_id})
    from drillai.engineering.architecture import _fresh, _get, program_capacity_basis

    org = auth.org_id or ""
    architecture, revision = await _get(session, org, architecture_id, lock=True)
    if (
        architecture.well_id != well_id
        or architecture.wellbore_id != wellbore_id
        or architecture.status != "draft"
        or revision.state != "draft"
    ):
        raise ValidationFailed("architecture must be a current draft in the selected wellbore")
    if await _fresh(session, org, architecture, revision, lock=True):
        raise Conflict("architecture source changed; refresh the architecture before binding it")
    run = (
        await session.execute(
            select(EngineRun).where(
                EngineRun.id == run_id,
                EngineRun.org_id == org,
                EngineRun.well_id == well_id,
                EngineRun.wellbore_id == wellbore_id,
                EngineRun.engine_key.in_(["wellbore.capacity", "wellbore.multi_annulus_capacity"]),
                EngineRun.status == "succeeded",
                EngineRun.input_source_kind == "well_architecture_revision",
                EngineRun.input_source_id == revision.id,
            )
        )
    ).scalar_one_or_none()
    geometry_key = "physical_inputs" if "physical_inputs" in revision.payload else "capacity_inputs"
    engine_key = (
        "wellbore.multi_annulus_capacity" if geometry_key == "physical_inputs" else "wellbore.capacity"
    )
    if (
        not run
        or not run.is_feasible
        or run.engine_key != engine_key
        or run.inputs != revision.payload.get(geometry_key)
    ):
        raise ValidationFailed("select a feasible capacity run of the exact current architecture revision")
    service._verify_engine_content(run)
    holes = [
        link["section_id"] for link in revision.payload.get("section_links", []) if link.get("kind") == "hole"
    ]
    elements = revision.payload[geometry_key].get(
        "components" if geometry_key == "physical_inputs" else "elements", []
    )
    if (
        len(holes) != len([element for element in elements if element.get("kind") in ("hole", "open_hole")])
        or len(holes) != len(set(holes))
        or set(holes) != set(design_snapshot["section_ids"])
    ):
        raise ValidationFailed("every architecture hole must be linked to a distinct selected master section")
    snapshot = {
        "artifact_id": architecture.id,
        "version_id": revision.id,
        "version_hash": revision.content_hash,
        "engine_run_id": run.id,
        "inputs_hash": run.inputs_hash,
        "outputs_hash": run.outputs_hash,
    }
    return snapshot, program_capacity_basis(run)


async def _rebind_program_architecture(
    session: AsyncSession,
    auth: AuthContext,
    service: EngineeringProductService,
    artifact: Artifact,
    model: Any,
    architecture_id: str,
    run_id: str,
) -> Any:
    """Replace only the unedited generated basis; leave every manual entry untouched."""
    from drillai.engineering.architecture import program_capacity_basis

    current = await service.get_current_version(artifact)
    await service.verify_revision_integrity(artifact, current)
    body = model.model_dump(mode="json")
    old = (current.payload or {}).get("architecture_snapshot")
    if body.get("architecture_snapshot") != old:
        raise Conflict("the prior architecture binding was edited; reconcile it before refreshing")
    if not artifact.well_id or not artifact.wellbore_id or not body.get("design_snapshot"):
        raise ValidationFailed("architecture rebinding requires a wellbore-wide linked well-design program")
    if old:
        prior = (
            await session.execute(
                select(EngineRun).where(
                    EngineRun.org_id == (auth.org_id or ""),
                    EngineRun.id == old["engine_run_id"],
                    EngineRun.input_source_kind == "well_architecture_revision",
                    EngineRun.input_source_id == old["version_id"],
                )
            )
        ).scalar_one_or_none()
        if not prior:
            raise Conflict("prior architecture run is missing; automatic replacement is unsafe")
        service._verify_engine_content(prior)
        if prior.inputs_hash != old["inputs_hash"] or prior.outputs_hash != old["outputs_hash"]:
            raise Conflict("prior architecture run changed; automatic replacement is unsafe")
        original = program_capacity_basis(prior)
        if (current.payload or {}).get("design_basis", []).count(original) != 1 or body["design_basis"].count(
            original
        ) != 1:
            raise Conflict("the generated architecture capacity basis was edited; reconcile it manually")
        body["design_basis"].remove(original)
    elif any(item.get("topic") == "architecture_capacity_scenario" for item in body["design_basis"]):
        raise Conflict("an unbound architecture capacity statement cannot be replaced automatically")
    body["architecture_snapshot"], basis = await _architecture_basis(
        session,
        auth,
        service,
        artifact.well_id,
        artifact.wellbore_id,
        body["design_snapshot"],
        architecture_id,
        run_id,
    )
    body["design_basis"].append(basis)
    return _parse_payload("program", body)


async def _refresh_program_well_design(
    session: AsyncSession,
    auth: AuthContext,
    service: EngineeringProductService,
    artifact: Artifact,
    model: Any,
) -> Any:
    require_permissions(auth.principal, "well.read")
    current = await service.get_current_version(artifact)
    await service.verify_revision_integrity(artifact, current)
    old_snapshot = (current.payload or {}).get("design_snapshot")
    body = model.model_dump(mode="json")
    if not old_snapshot or body.get("design_snapshot") != old_snapshot or not artifact.wellbore_id:
        raise ValidationFailed(
            "refresh requires the unchanged linked well-design snapshot of the current program"
        )
    for detail in old_snapshot.get("section_details", []):
        old_basis = section_design_basis(detail)
        if (
            old_basis not in (current.payload or {}).get("design_basis", [])
            or old_basis not in body["design_basis"]
        ):
            raise Conflict(
                "a source-linked section statement was edited; reconcile it without automatic replacement"
            )
        body["design_basis"].remove(old_basis)
    trajectory_id = old_snapshot.get("trajectory_id")
    old_trajectory = None
    old_run = None
    if trajectory_id:
        authorize(
            auth.principal,
            "survey.read",
            context={"well_id": artifact.well_id, "trajectory_id": trajectory_id},
        )
        require_permissions(auth.principal, "engine.read")
        old_trajectory = (
            await session.execute(
                select(Trajectory).where(
                    Trajectory.org_id == auth.org_id,
                    Trajectory.id == trajectory_id,
                    Trajectory.wellbore_id == artifact.wellbore_id,
                )
            )
        ).scalar_one_or_none()
        old_run = (
            await session.execute(
                select(EngineRun).where(
                    EngineRun.org_id == auth.org_id,
                    EngineRun.id == old_snapshot.get("trajectory_engine_run_id"),
                )
            )
        ).scalar_one_or_none()
        if not old_trajectory or not old_run:
            raise Conflict("the prior trajectory source is missing; its basis cannot be safely refreshed")
        service._verify_engine_content(old_run)
        old_basis = trajectory_basis(old_trajectory, old_run)
        if (
            old_basis not in (current.payload or {}).get("design_basis", [])
            or old_basis not in body["design_basis"]
        ):
            raise Conflict(
                "the source-linked trajectory statement was edited; reconcile it without automatic replacement"
            )
        latest = (
            await session.execute(
                select(Trajectory).where(
                    Trajectory.org_id == auth.org_id,
                    Trajectory.wellbore_id == artifact.wellbore_id,
                    Trajectory.name == old_trajectory.name,
                    Trajectory.kind == old_trajectory.kind,
                    Trajectory.is_current.is_(True),
                )
            )
        ).scalar_one_or_none()
        if not latest:
            raise Conflict("the linked planned-trajectory series has no current revision")
        trajectory_id = latest.id
        body["design_basis"].remove(old_basis)
    sections, trajectory, run = await load_design_sources(
        session, auth.org_id or "", artifact.wellbore_id, trajectory_id
    )
    if [section.id for section in sections] != old_snapshot.get("section_ids"):
        raise Conflict(
            "the section set changed; create a new draft rather than silently discarding or adding sections"
        )
    if [item.get("section_id") for item in body["sections"]] != old_snapshot.get("section_ids"):
        raise Conflict("the submitted section set differs from the source-linked design")
    for index, section in enumerate(sections):
        source = declared_program_section(section, index + 1)
        target = body["sections"][index]
        for key in (
            "hole_diameter",
            "planned_md_from",
            "planned_md_to",
            "mud_density_min",
            "mud_density_max",
        ):
            before, after = target.get(key), source.get(key)
            if isinstance(before, dict) and (
                before.get("state") == "conflicting"
                or (before.get("state") == "known" and before.get("source_kind") != "well_section")
            ):
                if after and after.get("state") == "known":
                    raise Conflict(
                        "refresh would overwrite an independently authored or conflicting section value; reconcile it explicitly",
                        details={"section_id": section.id, "field": key},
                    )
                continue
            target[key] = after
    if trajectory and run:
        service._verify_engine_content(run)
        body["design_basis"].append(trajectory_basis(trajectory, run))
    body["design_snapshot"] = make_snapshot(artifact.wellbore_id, sections, trajectory, run)
    body["design_basis"].extend(
        section_design_basis(item) for item in body["design_snapshot"]["section_details"]
    )
    return _parse_payload("program", body)


@router.post(
    "/engineering-products/{artifact_id}/versions",
    summary="Create a compare-and-swap revision",
    status_code=201,
)
async def revise_engineering_product(
    artifact_id: str,
    payload: EngineeringProductRevision,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("artifact.draft"))],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=160)] = None,
) -> dict[str, Any]:
    authorize(auth.principal, "artifact.draft", context={"artifact_id": artifact_id})
    service = _service(session, auth)
    artifact = await service.get(artifact_id)
    product_model = _parse_payload(artifact.kind, payload.payload)
    org_id = auth.org_id or ""
    replay_scope = f"engineering_product.revise:{artifact_id}"
    request_body = payload.model_dump(mode="json")
    replay = await replay_or_reserve(
        session,
        org_id=org_id,
        key=idempotency_key,
        scope=replay_scope,
        payload=request_body,
    )
    if replay is not None:
        return replay
    # Acquire the program/procedure before architecture and source locks. Procedure
    # review/export use the same downstream-to-upstream order; this also prevents
    # a stale candidate from being prepared after a competing revision commits.
    from drillai.engineering.architecture import _sqlite_write_lock

    await _sqlite_write_lock(session, Artifact, org_id, artifact_id)
    artifact = await service.get(artifact_id, for_update=True)
    if artifact.current_version != payload.expected_current_version:
        raise Conflict(
            "artifact changed since this draft was read",
            details={
                "expected_current_version": payload.expected_current_version,
                "actual_current_version": artifact.current_version,
            },
        )
    # Topology revisions acquire their own row before architecture and BHA sources.
    # Take that same order during an atomic architecture/topology rebind so the
    # bound topology cannot change while its architecture is being refreshed.
    topology = product_model.model_dump(mode="json").get("topology_snapshot")
    if payload.architecture_id and topology:
        from drillai.api.routers.circulation_design import _source

        top, revision = await _source(
            session, org_id, topology["artifact_id"], topology["revision_id"], lock=True
        )
        if (
            top.kind != "flow_topology"
            or top.well_id != artifact.well_id
            or top.wellbore_id != artifact.wellbore_id
            or top.project_id != artifact.project_id
            or top.status != "draft"
            or revision.state != "draft"
            or revision.version != top.current_version
            or revision.content_hash != topology["content_hash"]
        ):
            raise Conflict("topology binding is stale or outside the selected wellbore")
    if payload.refresh_well_design:
        if artifact.kind != "program":
            raise ValidationFailed("only a source-linked program can refresh its well-design basis")
        product_model = await _refresh_program_well_design(session, auth, service, artifact, product_model)
    if bool(payload.architecture_id) != bool(payload.architecture_run_id):
        raise ValidationFailed("architecture and capacity run must be selected together")
    if payload.architecture_id and payload.architecture_run_id:
        if artifact.kind != "program" or not payload.refresh_well_design:
            raise ValidationFailed("architecture rebinding requires an explicit well-design refresh")
        product_model = await _rebind_program_architecture(
            session,
            auth,
            service,
            artifact,
            product_model,
            payload.architecture_id,
            payload.architecture_run_id,
        )
    calculation = None
    if payload.capacity_scenario is not None:
        authorize(auth.principal, "engine.run", required_permission="engine.run")
        if artifact.kind != "program" or not artifact.well_id or not artifact.wellbore_id:
            raise ValidationFailed("capacity recalculation requires a wellbore-scoped drilling program")
        holes = declared_hole_intervals(product_model.model_dump(mode="json"))
        if artifact.section_id and (len(holes) != 1 or holes[0]["name"] != artifact.section_id):
            raise ValidationFailed(
                "a section-scoped program cannot recalculate a different or wider section scope"
            )
        resolver = DocumentScopeResolver(session, org_id=org_id)
        for hole in holes:
            await resolver.resolve(
                DocumentScope(
                    project_id=artifact.project_id,
                    well_id=artifact.well_id,
                    wellbore_id=artifact.wellbore_id,
                    section_id=hole["name"],
                )
            )
        scope = DocumentScope(
            project_id=artifact.project_id,
            well_id=artifact.well_id,
            wellbore_id=artifact.wellbore_id,
            section_id=artifact.section_id,
            operation_id=artifact.operation_id,
        )
        current = await service.get_current_version(artifact)
        await service.verify_revision_integrity(artifact, current)
        prior_runs = (
            (
                await session.execute(
                    select(EngineRun).where(
                        EngineRun.org_id == org_id,
                        EngineRun.id.in_(current.engine_run_ids or []),
                        EngineRun.engine_key == "wellbore.capacity",
                        EngineRun.input_source_kind == "program_capacity_scenario",
                    )
                )
            )
            .scalars()
            .all()
        )
        replace_basis = []
        for run in prior_runs:
            count = sum(element.get("kind") == "hole" for element in (run.inputs or {}).get("elements", []))
            try:
                canonical = (
                    generated_capacity_basis(count, run.outputs or {}, run.id)
                    if run.input_source_id
                    else legacy_generated_capacity_basis(run.outputs or {}, run.id)
                )
            except (KeyError, TypeError, ValueError):
                raise Conflict("cannot safely identify the prior generated capacity basis") from None
            if canonical in (current.payload or {}).get("design_basis", []):
                replace_basis.append(canonical)
        product_model, calculation = await _calculate_program_capacity(
            session,
            auth,
            product_model,
            holes,
            scope,
            payload.capacity_scenario.string_od_m,
            payload.capacity_scenario.string_id_m,
            replace_basis=replace_basis,
        )
    before_version = artifact.current_version
    artifact, version = await service.revise(
        artifact_id=artifact_id,
        expected_current_version=payload.expected_current_version,
        payload_model=product_model,
        linked_program_version_id=payload.linked_program_version_id,
        linked_program_was_supplied="linked_program_version_id" in payload.model_fields_set,
        change_reason=payload.change_reason,
        actor_id=auth.principal.id,
    )
    response = {"artifact": _artifact_json(artifact), "version": _version_json(version)}
    await _audit(
        session,
        request,
        auth,
        action="artifact.draft",
        permission="artifact.draft",
        artifact=artifact,
        version=version,
        before={"current_version": before_version},
        after={
            "current_version": artifact.current_version,
            "state": version.state,
            "content_hash": version.content_hash,
        },
        details={
            "operation": "revise",
            "change_reason": version.change_reason,
            "capacity_engine_run_id": calculation.engine_run_id if calculation else None,
        },
    )
    await complete(session, org_id=org_id, key=idempotency_key, scope=replay_scope, response=response)
    return response


@router.post("/engineering-products/{artifact_id}/reconcile-source", status_code=201)
async def reconcile_program_source(
    artifact_id: str,
    payload: SourceDecision,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("artifact.draft"))],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=160)] = None,
) -> dict[str, Any]:
    """Explicitly resolve one persisted conflicting section field into a new revision.

    The original observations remain in the prior revision and a server-authored decision
    snapshot. This does not refresh master data, approve a revision or recalculate engines.
    """
    authorize(auth.principal, "artifact.draft", context={"artifact_id": artifact_id})
    require_permissions(auth.principal, "well.read")
    if not payload.reason.strip():
        raise ValidationFailed("a non-blank reason is required")
    org = auth.org_id or ""
    replay_scope = f"engineering_product.reconcile:{artifact_id}"
    replay = await replay_or_reserve(
        session, org_id=org, key=idempotency_key, scope=replay_scope, payload=payload.model_dump(mode="json")
    )
    if replay is not None:
        return replay
    from drillai.engineering.architecture import _sqlite_write_lock

    await _sqlite_write_lock(session, Artifact, org, artifact_id)
    service = _service(session, auth)
    artifact = await service.get(artifact_id, for_update=True)
    if artifact.kind != "program" or not artifact.wellbore_id:
        raise ValidationFailed("source reconciliation requires a wellbore-scoped program")
    if artifact.current_version != payload.expected_current_version:
        raise Conflict("artifact changed since the conflict was read")
    current = await service.get_current_version(artifact)
    await service.verify_revision_integrity(artifact, current)
    rows = (current.payload or {}).get("sections") or []
    matches = [i for i, item in enumerate(rows) if item.get("section_id") == payload.section_id]
    if len(matches) != 1:
        raise ValidationFailed("select one unambiguous program section")
    index = matches[0]
    old = rows[index].get(payload.field)
    if not isinstance(old, dict) or old.get("state") != "conflicting":
        raise Conflict("the selected field is not a persisted unresolved conflict")
    await _sqlite_write_lock(session, WellSection, org, payload.section_id)
    section = (
        await session.execute(
            select(WellSection)
            .where(
                WellSection.org_id == org,
                WellSection.wellbore_id == artifact.wellbore_id,
                WellSection.id == payload.section_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if section is None:
        raise ValidationFailed("master section is unavailable in this wellbore")
    master = declared_program_section(section, index + 1).get(payload.field)
    if (
        master.get("value") if master and master.get("state") == "known" else None
    ) != payload.expected_master_value_si:
        raise Conflict("master value changed since comparison; reload before deciding")
    dimension = old["dimension"]
    if payload.decision == "observation":
        observations = old.get("observations") or []
        if payload.observation_index is None or payload.observation_index >= len(observations):
            raise ValidationFailed("select an existing observation")
        observation = observations[payload.observation_index]
        selected = {
            "state": "known",
            "dimension": dimension,
            "value": observation["value"],
            "unit": observation["unit"],
            "source_kind": observation["source_kind"],
            "source_ref": observation.get("source_ref"),
        }
    elif payload.decision == "master":
        if not master or master.get("state") != "known":
            raise ValidationFailed("the master section does not declare a known value for this field")
        selected = master
    elif payload.decision == "replacement":
        if payload.replacement_value is None or not payload.replacement_unit:
            raise ValidationFailed("a replacement requires an explicit value and unit")
        selected = {
            "state": "known",
            "dimension": dimension,
            "value": payload.replacement_value,
            "unit": payload.replacement_unit,
            "source_kind": "operator_entered",
        }
    else:
        selected = old

    def editable(value: Any) -> Any:
        if isinstance(value, list):
            return [editable(item) for item in value]
        if isinstance(value, dict):
            return {
                key: editable(item)
                for key, item in value.items()
                if key not in {"value_si", "canonical_unit", "entered_by", "entered_at"}
            }
        return value

    body = editable(current.payload)
    body["sections"][index][payload.field] = editable(selected)
    body.setdefault("source_reconciliations", []).append(
        {
            "section_id": payload.section_id,
            "field": payload.field,
            "decision": payload.decision,
            "reason": payload.reason,
            "actor": auth.principal.id,
            "decided_at": utc_now().isoformat(),
            "prior_revision_id": current.id,
            "before_json": json.dumps(old, ensure_ascii=False, sort_keys=True),
            "selected_json": json.dumps(selected, ensure_ascii=False, sort_keys=True),
            "master_json": json.dumps(master, ensure_ascii=False, sort_keys=True),
        }
    )
    model = _parse_payload("program", body)
    artifact, version = await service.revise(
        artifact_id=artifact_id,
        expected_current_version=payload.expected_current_version,
        payload_model=model,
        linked_program_version_id=None,
        linked_program_was_supplied=False,
        change_reason=f"Source reconciliation: {payload.reason}",
        actor_id=auth.principal.id,
        allow_reconciliation_append=True,
    )
    await _audit(
        session,
        request,
        auth,
        action="artifact.draft",
        permission="artifact.draft",
        artifact=artifact,
        version=version,
        details={
            "operation": "source_reconciliation",
            "section_id": payload.section_id,
            "field": payload.field,
            "decision": payload.decision,
        },
    )
    result = {"artifact": _artifact_json(artifact), "version": _version_json(version)}
    await complete(session, org_id=org, key=idempotency_key, scope=replay_scope, response=result)
    return result


@router.post(
    "/engineering-products/{artifact_id}/versions/{version_id}/validate",
    summary="Run deterministic validation against one immutable revision",
)
async def validate_engineering_product(
    artifact_id: str,
    version_id: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("artifact.draft"))],
) -> dict[str, Any]:
    authorize(
        auth.principal, "artifact.validate", context={"artifact_id": artifact_id, "version_id": version_id}
    )
    service = _service(session, auth)
    artifact = await service.get(artifact_id)
    version = await service.get_version(artifact, version_id)
    validation = await service.validate(artifact, version, actor_id=auth.principal.id)
    await _audit(
        session,
        request,
        auth,
        action="artifact.validate",
        permission="artifact.draft",
        artifact=artifact,
        version=version,
        after={"validation_state": validation["state"], "content_hash": validation["content_hash"]},
        details={
            "finding_count": len(validation.get("findings") or []),
            "ruleset": validation.get("ruleset"),
        },
    )
    return {"artifact": _artifact_json(artifact), "version": _version_json(version), "validation": validation}


@router.post(
    "/engineering-products/{artifact_id}/versions/{version_id}/submit",
    summary="Submit a current validated draft for independent review",
    status_code=202,
)
async def submit_engineering_product(
    artifact_id: str,
    version_id: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("action:artifact.submit"))],
) -> dict[str, Any]:
    authorize(
        auth.principal, "artifact.submit", context={"artifact_id": artifact_id, "version_id": version_id}
    )
    service = _service(session, auth)
    artifact = await service.get(artifact_id, for_update=True)
    version = await service.get_version(artifact, version_id)
    approval = await service.submit(artifact, version, actor_id=auth.principal.id)
    await _audit(
        session,
        request,
        auth,
        action="artifact.submit",
        permission="action:artifact.submit",
        artifact=artifact,
        version=version,
        before={"state": "draft"},
        after={"state": version.state, "approval_request_id": approval.id},
        details={"content_hash": version.content_hash},
    )
    return {
        "artifact": _artifact_json(artifact),
        "version": _version_json(version),
        "approval_request": _approval_json(approval),
    }


@router.post(
    "/engineering-products/{artifact_id}/versions/{version_id}/withdraw",
    summary="Withdraw a pending review, retaining its history and requiring fresh validation",
)
async def withdraw_engineering_product(
    artifact_id: str,
    version_id: str,
    payload: EngineeringProductWithdrawal,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("action:artifact.submit"))],
) -> dict[str, Any]:
    authorize(
        auth.principal, "artifact.submit", context={"artifact_id": artifact_id, "version_id": version_id}
    )
    service = _service(session, auth)
    artifact = await service.get(artifact_id, for_update=True)
    version = await service.get_version(artifact, version_id)
    approval = await service.withdraw(artifact, version, actor_id=auth.principal.id, reason=payload.reason)
    await _audit(
        session,
        request,
        auth,
        action="artifact.withdraw",
        permission="action:artifact.submit",
        artifact=artifact,
        version=version,
        before={"state": "in_review"},
        after={
            "state": version.state,
            "approval_request_id": approval.id,
            "approval_status": approval.status,
        },
        details={"content_hash": version.content_hash, "reason": payload.reason},
    )
    return {
        "artifact": _artifact_json(artifact),
        "version": _version_json(version),
        "approval_request": _approval_json(approval),
    }


@router.post(
    "/engineering-products/{artifact_id}/versions/{version_id}/review",
    summary="Record a distinct human review with written notes",
)
async def review_engineering_product(
    artifact_id: str,
    version_id: str,
    payload: EngineeringProductReview,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("action:artifact.review"))],
) -> dict[str, Any]:
    authorize(
        auth.principal, "artifact.review", context={"artifact_id": artifact_id, "version_id": version_id}
    )
    service = _service(session, auth)
    artifact = await service.get(artifact_id, for_update=True)
    version = await service.get_version(artifact, version_id)
    approval = await service.review(artifact, version, actor_id=auth.principal.id, notes=payload.notes)
    await _audit(
        session,
        request,
        auth,
        action="artifact.review",
        permission="action:artifact.review",
        artifact=artifact,
        version=version,
        after={
            "reviewed_by": version.reviewed_by,
            "reviewed_at": version.reviewed_at.isoformat() if version.reviewed_at else None,
        },
        details={
            "approval_request_id": approval.id,
            "content_hash": version.content_hash,
            "notes": payload.notes.strip(),
        },
    )
    return {
        "artifact": _artifact_json(artifact),
        "version": _version_json(version),
        "approval_request": _approval_json(approval),
    }


@router.post(
    "/engineering-products/{artifact_id}/versions/{version_id}/decision",
    summary="Approve or reject after an independent review",
)
async def decide_engineering_product(
    artifact_id: str,
    version_id: str,
    payload: EngineeringProductDecision,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("action:artifact.approve"))],
) -> dict[str, Any]:
    action = "artifact.approve" if payload.decision == "approved" else "artifact.reject"
    authorize(
        auth.principal,
        action,
        approval_id=payload.approval_id,
        context={"artifact_id": artifact_id, "version_id": version_id},
    )
    service = _service(session, auth)
    artifact = await service.get(artifact_id, for_update=True)
    version = await service.get_version(artifact, version_id)
    approval = await service.decide(
        artifact,
        version,
        approval_id=payload.approval_id,
        decision=payload.decision,
        actor_id=auth.principal.id,
        note=payload.note,
    )
    await _audit(
        session,
        request,
        auth,
        action=action,
        permission="action:artifact.approve",
        artifact=artifact,
        version=version,
        before={"state": "in_review", "approval_status": "pending"},
        after={"state": version.state, "approval_status": approval.status},
        details={
            "approval_request_id": approval.id,
            "content_hash": version.content_hash,
            "decision_note": payload.note.strip(),
        },
    )
    return {
        "artifact": _artifact_json(artifact),
        "version": _version_json(version),
        "approval_request": _approval_json(approval),
    }


@router.get(
    "/engineering-products/{artifact_id}/versions/{version_id}/exports/{export_format}",
    summary="Export a fingerprint-verified version as deterministic JSON or Markdown",
    response_class=Response,
)
async def export_engineering_product(
    artifact_id: str,
    version_id: str,
    export_format: Literal["json", "markdown"],
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("artifact.export"))],
) -> Response:
    authorize(
        auth.principal, "artifact.export", context={"artifact_id": artifact_id, "version_id": version_id}
    )
    service = _service(session, auth)
    artifact = await service.get(artifact_id)
    version = await service.get_version(artifact, version_id)
    integrity = await service.verify_revision_integrity(artifact, version)
    if integrity["linked_program"]:
        scope = DocumentScope(
            project_id=artifact.project_id,
            well_id=artifact.well_id,
            wellbore_id=artifact.wellbore_id,
            section_id=artifact.section_id,
            operation_id=artifact.operation_id,
        )
        linked = await service._get_linked_program_version(
            integrity["linked_program"], scope, lock_sources=True
        )
        if not linked:
            raise Conflict(
                "the linked program is no longer current and approved, or its source basis is stale; export is blocked"
            )
    engine_findings, _ = await service._engine_validation_data(
        artifact, version, integrity["source_lineage"], lock_sources=True
    )
    if any(
        finding.get("rule_key")
        in {
            "capacity_scenario_geometry_stale",
            "well_design_snapshot_stale",
            "well_design_evidence_incomplete",
            "architecture_snapshot_stale",
            "topology_snapshot_stale",
        }
        for finding in engine_findings
    ):
        raise Conflict(
            "a linked capacity or well-design basis is stale or incomplete; reconcile it before export"
        )
    export_payload = product_export_payload(
        artifact,
        version,
        linked_program_current_state=integrity["linked_program_state"],
        approval_history=[
            _approval_json(item) for item in await service.approval_history_for_version(version)
        ],
    )
    if export_format == "json":
        content = render_product_json(export_payload)
        media_type = "application/json; charset=utf-8"
        suffix = "json"
    else:
        content = render_product_markdown(export_payload)
        media_type = "text/markdown; charset=utf-8"
        suffix = "md"
    digest = hashlib.sha256(content).hexdigest()
    await _audit(
        session,
        request,
        auth,
        action="artifact.export",
        permission="artifact.export",
        artifact=artifact,
        version=version,
        details={
            "format": export_format,
            "content_hash": version.content_hash,
            "export_sha256": digest,
            "bytes": len(content),
            "linked_program_current_state": integrity["linked_program_state"],
        },
    )
    filename = f"{artifact.kind}-revision-{version.version}.{suffix}"
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "ETag": f'"{digest}"',
        },
    )


__all__ = ["router"]
