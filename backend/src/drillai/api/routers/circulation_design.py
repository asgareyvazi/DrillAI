"""Well-scoped revisioned circulation inputs and exact-source calculation scenarios.

This is a deliberately bounded Newtonian screening workflow, not an approved design.
"""

from __future__ import annotations

import datetime as dt
import math
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from drillai.api.deps import AuthContext, get_db, require
from drillai.api.routers.engineering_products import _artifact_json, _audit, _version_json
from drillai.api.serializers import engine_run_out
from drillai.core.clock import utc_now
from drillai.core.errors import Conflict, NotFound, ValidationFailed
from drillai.core.idempotency import complete, replay_or_reserve
from drillai.core.serialization import content_hash
from drillai.db.models import Artifact, ArtifactVersion, EngineRun, Trajectory
from drillai.documents.scope import DocumentScope, DocumentScopeResolver
from drillai.engineering.architecture import _fresh, _get, _sqlite_write_lock
from drillai.engines.service import execute_engine
from drillai.security.actions import authorize
from drillai.security.rbac import require_permissions

router = APIRouter(tags=["circulation-design"])


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class RheologyReading(StrictModel):
    shear_rate_per_s: float = Field(gt=0)
    shear_stress_pa: float = Field(gt=0)


class FluidSample(StrictModel):
    sample_id: str = Field(min_length=1, max_length=160)
    fluid_name: str = Field(min_length=1, max_length=200)
    sampled_at: dt.datetime
    sampling_location: str = Field(min_length=1, max_length=300)
    density_si: float = Field(gt=0, le=5000, description="kg/m3")
    temperature_k: float = Field(gt=0, le=1000, description="measured sample temperature, K")
    instrument: str = Field(min_length=1, max_length=200)
    calibration_basis: str = Field(min_length=1, max_length=500)
    newtonian_model_basis: str = Field(
        min_length=1,
        max_length=500,
        description="Declared reason for applying the Newtonian fit; not verification",
    )
    source_reference: str = Field(
        min_length=1, max_length=500, description="User-declared source, not verification"
    )
    source_revision: str = Field(min_length=1, max_length=200)
    readings: list[RheologyReading] = Field(min_length=2, max_length=100)

    @model_validator(mode="after")
    def valid_sample(self) -> FluidSample:
        if self.sampled_at.utcoffset() is None:
            raise ValueError("sample timestamp must include a timezone")
        if len({r.shear_rate_per_s for r in self.readings}) < 2:
            raise ValueError("at least two distinct measured shear rates are required")
        if any(
            not x.strip()
            for x in (
                self.sample_id,
                self.fluid_name,
                self.instrument,
                self.calibration_basis,
                self.newtonian_model_basis,
                self.source_reference,
                self.source_revision,
                self.sampling_location,
            )
        ):
            raise ValueError("sample and provenance fields must not be blank")
        return self


class Assembly(StrictModel):
    architecture_id: str = Field(min_length=1, max_length=64)
    architecture_revision_id: str = Field(min_length=1, max_length=64)
    pipe_string_id: str = Field(min_length=1, max_length=64)
    ordered_component_ids: list[str] = Field(min_length=1, max_length=200)
    return_annulus_id: str = Field(min_length=3, max_length=130)
    continuity_basis: str = Field(min_length=1, max_length=500)
    uniform_bores_basis: str = Field(min_length=1, max_length=500)
    concentric_basis: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def declarations(self) -> Assembly:
        if len(set(self.ordered_component_ids)) != len(self.ordered_component_ids):
            raise ValueError("assembly components must be unique")
        if any(
            not s.strip() for s in (self.continuity_basis, self.uniform_bores_basis, self.concentric_basis)
        ):
            raise ValueError("flow-path assumptions require explicit nonblank bases")
        return self


class SourceCreate(StrictModel):
    title: str = Field(min_length=1, max_length=300)
    wellbore_id: str = Field(min_length=1, max_length=64)
    kind: Literal["fluid_sample", "tubular_assembly"]
    fluid: FluidSample | None = None
    assembly: Assembly | None = None

    @model_validator(mode="after")
    def exactly_one(self) -> SourceCreate:
        if (
            not self.title.strip()
            or (self.kind == "fluid_sample") != (self.fluid is not None)
            or ((self.kind == "tubular_assembly") != (self.assembly is not None))
        ):
            raise ValueError("select exactly the matching source payload and a title")
        return self


class SourceRevision(StrictModel):
    expected_current_version: int = Field(ge=1)
    change_reason: str = Field(min_length=1, max_length=2000)
    fluid: FluidSample | None = None
    assembly: Assembly | None = None


class ScenarioCreate(StrictModel):
    title: str = Field(min_length=1, max_length=300)
    wellbore_id: str = Field(min_length=1, max_length=64)
    assembly_id: str = Field(min_length=1, max_length=64)
    assembly_revision_id: str = Field(min_length=1, max_length=64)
    fluid_id: str = Field(min_length=1, max_length=64)
    fluid_revision_id: str = Field(min_length=1, max_length=64)
    trajectory_id: str = Field(min_length=1, max_length=64)
    bit_md_si: float = Field(gt=0)
    flow_rate_si: float = Field(gt=0)
    total_flow_area_si: float = Field(gt=0)
    discharge_coefficient: float = Field(gt=0, le=1)
    surface_loss_si: float = Field(ge=0)
    input_basis: str = Field(min_length=1, max_length=500)


async def _source(
    session: AsyncSession, org: str, artifact_id: str, version_id: str | None = None, *, lock: bool = False
) -> tuple[Artifact, ArtifactVersion]:
    if lock:
        await _sqlite_write_lock(session, Artifact, org, artifact_id)
    query = select(Artifact).where(
        Artifact.id == artifact_id,
        Artifact.org_id == org,
        Artifact.kind.in_(("fluid_sample", "tubular_assembly", "circulation_scenario")),
    )
    artifact = (
        await session.execute(
            (query.with_for_update() if lock else query).execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if not artifact:
        raise NotFound("circulation source not found")
    query_v = select(ArtifactVersion).where(
        ArtifactVersion.org_id == org, ArtifactVersion.artifact_id == artifact.id
    )
    query_v = (
        query_v.where(ArtifactVersion.id == version_id)
        if version_id
        else query_v.where(ArtifactVersion.version == artifact.current_version)
    )
    version = (await session.execute(query_v)).scalar_one_or_none()
    if not version:
        raise NotFound("circulation source revision not found")
    if version.schema_key != artifact.kind or version.content_hash != content_hash(version.payload):
        raise Conflict("circulation source revision integrity check failed")
    return artifact, version


def _fit(fluid: FluidSample) -> dict[str, Any]:
    rates = [r.shear_rate_per_s for r in fluid.readings]
    stresses = [r.shear_stress_pa for r in fluid.readings]
    slope = sum(x * y for x, y in zip(rates, stresses, strict=True)) / sum(x * x for x in rates)
    residuals = [y - slope * x for x, y in zip(rates, stresses, strict=True)]
    rmse = math.sqrt(sum(r * r for r in residuals) / len(residuals))
    if not all(math.isfinite(x) for x in (slope, rmse)) or slope <= 0:
        raise ValidationFailed("Newtonian fit is outside the supported numerical range")
    return {
        "model": "newtonian_origin_least_squares",
        "viscosity_si": slope,
        "rmse_pa": rmse,
        "residuals_pa": residuals,
        "min_shear_per_s": min(rates),
        "max_shear_per_s": max(rates),
        "limitations": [
            "User-declared measurements and calibration have not been verified.",
            "A linear fit does not establish Newtonian fluid behavior or downhole properties.",
        ],
    }


async def _assembly_check(
    session: AsyncSession, org: str, well: str, bore: str, assembly: Assembly, *, lock: bool = False
) -> tuple[Artifact, ArtifactVersion]:
    architecture, revision = await _get(
        session, org, assembly.architecture_id, assembly.architecture_revision_id, lock=lock
    )
    if architecture.well_id != well or architecture.wellbore_id != bore:
        raise ValidationFailed("assembly architecture must belong to the selected well and wellbore")
    if (
        architecture.status != "draft"
        or revision.state != "draft"
        or architecture.current_version != revision.version
        or await _fresh(session, org, architecture, revision, lock=lock)
    ):
        raise Conflict("assembly architecture is stale; select current fresh geometry")
    physical = revision.payload.get("physical_inputs")
    if not physical:
        raise ValidationFailed("assembly requires a physical multi-annulus architecture")
    components = sorted(
        (c for c in physical["components"] if c["string_id"] == assembly.pipe_string_id),
        key=lambda c: c["from_depth_si"],
    )
    if not components or [c["component_id"] for c in components] != assembly.ordered_component_ids:
        raise ValidationFailed(
            "assembly must explicitly enumerate the ordered components of the selected string"
        )
    if any(c["kind"] not in {"drillpipe", "hwdp", "drillcollar"} for c in components):
        raise ValidationFailed(
            "this calculation supports only straight-bore drillpipe, HWDP and drill collars"
        )
    return architecture, revision


async def _payload(
    session: AsyncSession,
    org: str,
    well: str,
    bore: str,
    kind: str,
    fluid: FluidSample | None,
    assembly: Assembly | None,
) -> dict[str, Any]:
    if kind == "fluid_sample" and fluid is not None and assembly is None:
        return {"fluid": fluid.model_dump(mode="json"), "fit": _fit(fluid)}
    if kind == "tubular_assembly" and assembly is not None and fluid is None:
        _, architecture = await _assembly_check(session, org, well, bore, assembly, lock=True)
        return {"assembly": assembly.model_dump(mode="json"), "architecture_hash": architecture.content_hash}
    raise ValidationFailed("source payload must match its kind")


def _response(artifact: Artifact, version: ArtifactVersion) -> dict[str, Any]:
    return {
        "artifact": _artifact_json(artifact),
        "version": _version_json(version),
        "is_current_revision": artifact.current_version == version.version,
    }


@router.post("/wells/{well_id}/circulation-sources", status_code=201)
async def create_source(
    well_id: str,
    payload: SourceCreate,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("artifact.draft"))],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=160)] = None,
):
    require_permissions(auth.principal, "well.read")
    authorize(auth.principal, "artifact.draft", context={"well_id": well_id})
    org = auth.org_id or ""
    scope = await DocumentScopeResolver(session, org_id=org).resolve(
        DocumentScope(well_id=well_id, wellbore_id=payload.wellbore_id)
    )
    replay_scope = f"circulation_source.create:{well_id}"
    replay = await replay_or_reserve(
        session, org_id=org, key=idempotency_key, scope=replay_scope, payload=payload.model_dump(mode="json")
    )
    if replay is not None:
        return replay
    body = await _payload(
        session, org, well_id, payload.wellbore_id, payload.kind, payload.fluid, payload.assembly
    )
    now = utc_now()
    artifact = Artifact(
        org_id=org,
        project_id=scope.project_id,
        well_id=well_id,
        wellbore_id=payload.wellbore_id,
        kind=payload.kind,
        title=payload.title.strip(),
        status="draft",
        current_version=1,
        owner=auth.principal.id,
        domain_pack="drilling_engineering",
        tags=[],
        is_template=False,
        is_demo_fixture=False,
    )
    session.add(artifact)
    await session.flush()
    version = ArtifactVersion(
        org_id=org,
        artifact_id=artifact.id,
        version=1,
        state="draft",
        schema_key=payload.kind,
        schema_version=1,
        payload=body,
        authored_by=auth.principal.id,
        authored_at=now,
        change_reason="Initial draft",
        content_hash=content_hash(body),
        validation_summary={},
        engine_run_ids=[],
    )
    session.add(version)
    await session.flush()
    await _audit(
        session,
        request,
        auth,
        action="artifact.draft",
        permission="artifact.draft",
        artifact=artifact,
        version=version,
    )
    result = _response(artifact, version)
    await complete(session, org_id=org, key=idempotency_key, scope=replay_scope, response=result)
    return result


@router.post("/circulation-sources/{artifact_id}/revisions", status_code=201)
async def revise_source(
    artifact_id: str,
    payload: SourceRevision,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("artifact.draft"))],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=160)] = None,
):
    require_permissions(auth.principal, "well.read")
    authorize(auth.principal, "artifact.draft", context={"artifact_id": artifact_id})
    org = auth.org_id or ""
    replay_scope = f"circulation_source.revise:{artifact_id}"
    replay = await replay_or_reserve(
        session, org_id=org, key=idempotency_key, scope=replay_scope, payload=payload.model_dump(mode="json")
    )
    if replay is not None:
        return replay
    artifact, current = await _source(session, org, artifact_id, lock=True)
    if (
        artifact.kind == "circulation_scenario"
        or artifact.current_version != payload.expected_current_version
    ):
        raise Conflict("source changed or cannot be revised")
    if not payload.change_reason.strip():
        raise ValidationFailed("a revision reason is required")
    body = await _payload(
        session,
        org,
        artifact.well_id or "",
        artifact.wellbore_id or "",
        artifact.kind,
        payload.fluid,
        payload.assembly,
    )
    now = utc_now()
    next_version = current.version + 1
    changed = await session.execute(
        update(Artifact)
        .where(
            Artifact.id == artifact.id,
            Artifact.org_id == org,
            Artifact.current_version == payload.expected_current_version,
        )
        .values(current_version=next_version, updated_at=now)
        .execution_options(synchronize_session=False)
    )
    if changed.rowcount != 1:
        raise Conflict("source changed concurrently")
    artifact.current_version = next_version
    current.state = "superseded"
    version = ArtifactVersion(
        org_id=org,
        artifact_id=artifact.id,
        version=next_version,
        state="draft",
        schema_key=artifact.kind,
        schema_version=1,
        payload=body,
        authored_by=auth.principal.id,
        authored_at=now,
        change_reason=payload.change_reason.strip(),
        supersedes_version_id=current.id,
        content_hash=content_hash(body),
        validation_summary={},
        engine_run_ids=[],
    )
    session.add(version)
    await session.flush()
    await _audit(
        session,
        request,
        auth,
        action="artifact.draft",
        permission="artifact.draft",
        artifact=artifact,
        version=version,
    )
    result = _response(artifact, version)
    await complete(session, org_id=org, key=idempotency_key, scope=replay_scope, response=result)
    return result


@router.get("/wells/{well_id}/circulation-sources")
async def list_sources(
    well_id: str,
    wellbore_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("artifact.read"))],
):
    require_permissions(auth.principal, "well.read")
    authorize(auth.principal, "artifact.read", context={"well_id": well_id})
    org = auth.org_id or ""
    await DocumentScopeResolver(session, org_id=org).resolve(
        DocumentScope(well_id=well_id, wellbore_id=wellbore_id)
    )
    artifacts = (
        (
            await session.execute(
                select(Artifact)
                .where(
                    Artifact.org_id == org,
                    Artifact.well_id == well_id,
                    Artifact.wellbore_id == wellbore_id,
                    Artifact.kind.in_(("fluid_sample", "tubular_assembly", "circulation_scenario")),
                )
                .order_by(Artifact.updated_at.desc())
            )
        )
        .scalars()
        .all()
    )
    items = []
    for artifact in artifacts:
        _, version = await _source(session, org, artifact.id)
        item = _response(artifact, version)
        if artifact.kind == "circulation_scenario":
            item["changed_sources"] = await _scenario_changes(session, org, artifact, version)
            runs = (
                (
                    await session.execute(
                        select(EngineRun).where(
                            EngineRun.org_id == org,
                            EngineRun.input_source_kind == "circulation_scenario",
                            EngineRun.input_source_id == version.id,
                        )
                    )
                )
                .scalars()
                .all()
            )
            item["runs"] = [
                engine_run_out(r)
                for r in runs
                if r.well_id == well_id
                and r.wellbore_id == wellbore_id
                and r.engine_key == "hydraulics.concentric_circulation"
                and r.inputs == version.payload["inputs"]
                and r.inputs_hash == content_hash(r.inputs)
                and r.outputs_hash == content_hash(r.outputs)
            ]
            if len(item["runs"]) != 1 or [r["id"] for r in item["runs"]] != version.engine_run_ids:
                item["changed_sources"].append("calculation_integrity")
        items.append(item)
    return {"items": items, "total": len(items)}


@router.get("/circulation-sources/{artifact_id}/revisions")
async def source_history(
    artifact_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("artifact.read"))],
):
    require_permissions(auth.principal, "well.read")
    org = auth.org_id or ""
    artifact, _ = await _source(session, org, artifact_id)
    authorize(
        auth.principal, "artifact.read", context={"well_id": artifact.well_id, "artifact_id": artifact.id}
    )
    versions = (
        (
            await session.execute(
                select(ArtifactVersion)
                .where(ArtifactVersion.org_id == org, ArtifactVersion.artifact_id == artifact.id)
                .order_by(ArtifactVersion.version.desc())
                .limit(200)
            )
        )
        .scalars()
        .all()
    )
    items = []
    for version in versions:
        _, checked = await _source(session, org, artifact.id, version.id)
        items.append(_response(artifact, checked))
    return {"items": items, "total": len(items)}


async def _scenario_changes(
    session: AsyncSession, org: str, artifact: Artifact, version: ArtifactVersion
) -> list[str]:
    changes = []
    for key in ("fluid", "assembly"):
        ref = version.payload[key]
        try:
            source, source_version = await _source(session, org, ref["artifact_id"], ref["revision_id"])
            if (
                source.well_id != artifact.well_id
                or source.wellbore_id != artifact.wellbore_id
                or source.status != "draft"
                or source_version.state != "draft"
                or source.current_version != source_version.version
                or source_version.content_hash != ref.get("hash")
            ):
                changes.append(key)
        except (NotFound, Conflict):
            changes.append(key)
    ref = version.payload["architecture"]
    try:
        arch, av = await _get(session, org, ref["artifact_id"], ref["revision_id"])
        if (
            arch.well_id != artifact.well_id
            or arch.wellbore_id != artifact.wellbore_id
            or arch.status != "draft"
            or av.state != "draft"
            or arch.current_version != av.version
            or av.content_hash != ref.get("hash")
            or await _fresh(session, org, arch, av)
        ):
            changes.append("architecture")
    except (NotFound, Conflict):
        changes.append("architecture")
    survey = version.payload["trajectory"]
    trajectory = (
        await session.execute(
            select(Trajectory).where(
                Trajectory.org_id == org,
                Trajectory.wellbore_id == artifact.wellbore_id,
                Trajectory.id == survey["id"],
            )
        )
    ).scalar_one_or_none()
    trajectory_run = (
        await session.execute(
            select(EngineRun).where(
                EngineRun.org_id == org,
                EngineRun.well_id == artifact.well_id,
                EngineRun.wellbore_id == artifact.wellbore_id,
                EngineRun.id == survey["run_id"],
                EngineRun.engine_key == "trajectory.minimum_curvature",
            )
        )
    ).scalar_one_or_none()
    if (
        not trajectory
        or not trajectory.is_current
        or trajectory.engine_run_id != survey["run_id"]
        or not trajectory_run
        or trajectory_run.inputs_hash != survey.get("inputs_hash")
        or trajectory_run.outputs_hash != survey.get("outputs_hash")
        or trajectory_run.inputs_hash != content_hash(trajectory_run.inputs)
        or trajectory_run.outputs_hash != content_hash(trajectory_run.outputs)
    ):
        changes.append("trajectory")
    return changes


@router.post("/wells/{well_id}/circulation-scenarios", status_code=201)
async def create_scenario(
    well_id: str,
    payload: ScenarioCreate,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require("artifact.draft"))],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=160)] = None,
):
    require_permissions(auth.principal, "well.read")
    authorize(auth.principal, "artifact.draft", context={"well_id": well_id})
    authorize(auth.principal, "engine.run", required_permission="engine.run")
    if not payload.title.strip() or not payload.input_basis.strip():
        raise ValidationFailed("title and input basis must not be blank")
    org = auth.org_id or ""
    scope = await DocumentScopeResolver(session, org_id=org).resolve(
        DocumentScope(well_id=well_id, wellbore_id=payload.wellbore_id)
    )
    replay_scope = f"circulation_scenario.create:{well_id}"
    replay = await replay_or_reserve(
        session, org_id=org, key=idempotency_key, scope=replay_scope, payload=payload.model_dump(mode="json")
    )
    if replay is not None:
        return replay
    sources = {}
    for aid, vid in sorted(
        [(payload.fluid_id, payload.fluid_revision_id), (payload.assembly_id, payload.assembly_revision_id)]
    ):
        source, revision = await _source(session, org, aid, vid, lock=True)
        if (
            source.well_id != well_id
            or source.wellbore_id != payload.wellbore_id
            or source.status != "draft"
            or revision.state != "draft"
            or source.current_version != revision.version
        ):
            raise Conflict("select current circulation sources from this exact wellbore")
        sources[source.kind] = (source, revision)
    if set(sources) != {"fluid_sample", "tubular_assembly"}:
        raise ValidationFailed("select one fluid sample and one tubular assembly")
    fluid, fv = sources["fluid_sample"]
    assembly, av = sources["tubular_assembly"]
    spec = Assembly.model_validate(av.payload["assembly"])
    architecture, ar = await _assembly_check(session, org, well_id, payload.wellbore_id, spec, lock=True)
    if ar.content_hash != av.payload["architecture_hash"]:
        raise Conflict("assembly's pinned architecture hash changed")
    await _sqlite_write_lock(session, Trajectory, org, payload.trajectory_id)
    trajectory = (
        await session.execute(
            select(Trajectory)
            .where(
                Trajectory.org_id == org,
                Trajectory.wellbore_id == payload.wellbore_id,
                Trajectory.id == payload.trajectory_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if not trajectory or not trajectory.is_current or not trajectory.engine_run_id:
        raise ValidationFailed("select a current trajectory in this wellbore")
    run = (
        await session.execute(
            select(EngineRun).where(
                EngineRun.org_id == org,
                EngineRun.well_id == well_id,
                EngineRun.wellbore_id == payload.wellbore_id,
                EngineRun.id == trajectory.engine_run_id,
                EngineRun.engine_key == "trajectory.minimum_curvature",
            )
        )
    ).scalar_one_or_none()
    if (
        not run
        or run.status != "succeeded"
        or not run.is_feasible
        or run.inputs_hash != content_hash(run.inputs)
        or run.outputs_hash != content_hash(run.outputs)
    ):
        raise Conflict("trajectory run is missing, infeasible or has failed integrity checks")
    out = run.outputs
    if out.get("datum") in {None, "unknown"}:
        raise ValidationFailed("trajectory requires an explicit vertical datum")
    stations = [
        {k: row[k] for k in ("md_si", "tvd_si", "inclination_deg", "azimuth_deg")}
        for row in out.get("stations", [])
    ]
    fit = fv.payload["fit"]
    f = fv.payload["fluid"]
    engine_inputs = {
        "physical": ar.payload["physical_inputs"],
        "pipe_string_id": spec.pipe_string_id,
        "return_annulus_id": spec.return_annulus_id,
        "bit_md_si": payload.bit_md_si,
        "density_si": f["density_si"],
        "viscosity_si": fit["viscosity_si"],
        "measured_shear_max_per_s": fit["max_shear_per_s"],
        "flow_rate_si": payload.flow_rate_si,
        "total_flow_area_si": payload.total_flow_area_si,
        "discharge_coefficient": payload.discharge_coefficient,
        "surface_loss_si": payload.surface_loss_si,
        "survey_datum": out["datum"],
        "survey": stations,
        "continuous_return_declared": True,
        "uniform_bores_declared": True,
        "concentric_declared": True,
    }
    body = {
        "fluid": {"artifact_id": fluid.id, "revision_id": fv.id, "hash": fv.content_hash},
        "assembly": {"artifact_id": assembly.id, "revision_id": av.id, "hash": av.content_hash},
        "architecture": {"artifact_id": architecture.id, "revision_id": ar.id, "hash": ar.content_hash},
        "trajectory": {
            "id": trajectory.id,
            "version": trajectory.version,
            "run_id": run.id,
            "inputs_hash": run.inputs_hash,
            "outputs_hash": run.outputs_hash,
        },
        "input_basis": payload.input_basis,
        "inputs": engine_inputs,
    }
    now = utc_now()
    artifact = Artifact(
        org_id=org,
        project_id=scope.project_id,
        well_id=well_id,
        wellbore_id=payload.wellbore_id,
        kind="circulation_scenario",
        title=payload.title.strip(),
        status="draft",
        current_version=1,
        owner=auth.principal.id,
        domain_pack="drilling_engineering",
        tags=[],
        is_template=False,
        is_demo_fixture=False,
    )
    session.add(artifact)
    await session.flush()
    version = ArtifactVersion(
        org_id=org,
        artifact_id=artifact.id,
        version=1,
        state="draft",
        schema_key=artifact.kind,
        schema_version=1,
        payload=body,
        authored_by=auth.principal.id,
        authored_at=now,
        change_reason="Initial declared circulation scenario",
        content_hash=content_hash(body),
        validation_summary={},
        engine_run_ids=[],
    )
    session.add(version)
    await session.flush()
    execution = await execute_engine(
        session,
        engine_key="hydraulics.concentric_circulation",
        inputs=engine_inputs,
        org_id=org,
        subject_kind="well",
        subject_id=well_id,
        project_id=scope.project_id,
        well_id=well_id,
        wellbore_id=payload.wellbore_id,
        input_source_kind="circulation_scenario",
        input_source_id=version.id,
        triggered_by="api",
        triggered_by_id=auth.principal.id,
    )
    version.engine_run_ids = [execution.engine_run_id]
    await _audit(
        session,
        request,
        auth,
        action="engine.run",
        permission="engine.run",
        artifact=artifact,
        version=version,
        details={"engine_run_id": execution.engine_run_id},
    )
    result = {**_response(artifact, version), "calculation": execution.to_payload()}
    await complete(session, org_id=org, key=idempotency_key, scope=replay_scope, response=result)
    return result
