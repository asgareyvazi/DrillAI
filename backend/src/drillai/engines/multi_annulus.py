"""Concentric, segmented physical capacity calculation for declared well architecture.

The declared complete geometry is a nominal scenario, not proof of installed geometry,
cement placement, hydraulic connectivity or field fitness. All depths are measured depths.
"""

from __future__ import annotations

import math
from itertools import pairwise
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from drillai.core.errors import EngineInputInvalid
from drillai.engines.contract import EngineResult, EngineSpec, FunctionEngine
from drillai.engines.registry import register_engine
from drillai.units.registry import quantity_field


class PhysicalComponent(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    component_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    string_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    kind: Literal[
        "hole", "casing", "liner", "tieback", "riser", "drillpipe", "hwdp", "drillcollar", "tubing", "bha"
    ]
    name: str = Field(min_length=1, max_length=200)
    status: Literal["planned", "installed", "observed"]
    from_depth_si: float = quantity_field(..., "m", ge=0)
    to_depth_si: float = quantity_field(..., "m", gt=0)
    od_si: float = quantity_field(..., "m", gt=0, description="Tubular OD or declared hole diameter")
    id_si: float | None = quantity_field(None, "m", gt=0, description="Tubular internal diameter")
    diameter_basis: Literal["nominal", "caliper", "measured"]
    source_reference: str | None = Field(default=None, max_length=500)
    source_revision: str | None = Field(default=None, max_length=200)
    grade: str | None = Field(default=None, max_length=100)
    connection: str | None = Field(default=None, max_length=200)
    linear_mass_si: float | None = quantity_field(None, "kg/m", gt=0)

    @model_validator(mode="after")
    def geometry(self) -> PhysicalComponent:
        if self.to_depth_si <= self.from_depth_si:
            raise ValueError("component bottom must be below its top in measured depth")
        if self.kind == "hole":
            if self.id_si is not None:
                raise ValueError("hole uses its declared bore diameter, not an ID")
        elif self.id_si is None or self.id_si >= self.od_si:
            raise ValueError("each tubular requires an ID strictly smaller than its OD")
        return self


class CementStage(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    stage_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    annulus_id: str = Field(min_length=3, max_length=130)
    from_depth_si: float = quantity_field(..., "m", ge=0)
    to_depth_si: float = quantity_field(..., "m", gt=0)
    excess_fraction: float = quantity_field(
        ..., "1", ge=0, le=10, description="Explicit user-specified excess fraction"
    )
    basis: str = Field(min_length=1, max_length=500)
    spacer_volume_si: float | None = quantity_field(None, "m3", ge=0)
    displacement_volume_si: float | None = quantity_field(None, "m3", ge=0)

    @model_validator(mode="after")
    def check_depths(self) -> CementStage:
        if self.to_depth_si <= self.from_depth_si or not self.basis.strip():
            raise ValueError("cement stage requires an increasing interval and stated excess basis")
        return self


class PhysicalCapacityInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    components: list[PhysicalComponent] = Field(min_length=1, max_length=200)
    geometry_complete_declared: Literal[True] = Field(
        description="Caller declares all relevant concentric components are represented"
    )
    cement_stages: list[CementStage] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def identities_and_continuity(self) -> PhysicalCapacityInput:
        stage_ids = [stage.stage_id for stage in self.cement_stages]
        if len(stage_ids) != len(set(stage_ids)):
            raise ValueError("cement stage identities must be unique")
        for index, first in enumerate(self.cement_stages):
            for second in self.cement_stages[index + 1 :]:
                if (
                    first.annulus_id == second.annulus_id
                    and first.from_depth_si < second.to_depth_si
                    and second.from_depth_si < first.to_depth_si
                ):
                    raise ValueError("cement stages cannot overlap in the same annulus")
        ids = [c.component_id for c in self.components]
        if len(ids) != len(set(ids)):
            raise ValueError("component identities must be unique")
        groups: dict[str, list[PhysicalComponent]] = {}
        for c in self.components:
            if c.string_id == "axis":
                raise ValueError("axis is reserved for an explicitly empty bore")
            groups.setdefault(c.string_id, []).append(c)
        for group in groups.values():
            if any(c.kind == "hole" for c in group) and any(c.kind != "hole" for c in group):
                raise ValueError("a string identity cannot refer to both a hole and a tubular")
            ordered = sorted(group, key=lambda c: c.from_depth_si)
            for a, b in pairwise(ordered):
                if a.to_depth_si != b.from_depth_si:
                    raise ValueError("components of a string must be contiguous and non-overlapping")
        return self


class AnnulusSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    annulus_id: str
    inner_string_id: str
    outer_string_id: str
    inner_component_id: str | None
    outer_component_id: str
    from_depth_si: float
    to_depth_si: float
    inner_od_si: float
    outer_bore_si: float
    capacity_si: float
    volume_si: float


class ComponentVolume(BaseModel):
    model_config = ConfigDict(extra="forbid")
    component_id: str
    string_id: str
    from_depth_si: float
    to_depth_si: float
    internal_capacity_si: float
    external_area_si: float
    wall_area_si: float
    wall_volume_si: float
    internal_volume_si: float


class AnnulusTotal(BaseModel):
    annulus_id: str
    volume_si: float


class CementStageResult(BaseModel):
    stage_id: str
    annulus_id: str
    from_depth_si: float
    to_depth_si: float
    geometry_volume_si: float
    excess_fraction: float
    excess_volume_si: float
    required_slurry_volume_si: float
    basis: str
    spacer_volume_si: float | None
    displacement_volume_si: float | None


class PhysicalCapacityOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cement_stages: list[CementStageResult]
    annulus_segments: list[AnnulusSegment]
    annulus_totals: list[AnnulusTotal]
    components: list[ComponentVolume]
    total_annular_volume_si: float
    innermost_flow_volume_si: float
    total_fluid_volume_si: float
    total_wall_displacement_si: float
    assumptions: list[str]


def compute_physical_capacity(inputs: PhysicalCapacityInput) -> EngineResult:
    components = inputs.components
    holes = [c for c in components if c.kind == "hole"]
    tubes = [c for c in components if c.kind != "hole"]
    if not holes:
        raise EngineInputInvalid(
            "a declared hole boundary is required", details={"engine": "wellbore.multi_annulus_capacity"}
        )
    boundaries = sorted({0.0, *(v for c in components for v in (c.from_depth_si, c.to_depth_si))})
    segments: list[AnnulusSegment] = []
    totals: dict[str, float] = {}
    core = 0.0
    previous_order: list[str] = []
    for top, bottom in pairwise(boundaries):
        active_holes = [c for c in holes if c.from_depth_si <= top and c.to_depth_si >= bottom]
        active_tubes = sorted(
            (c for c in tubes if c.from_depth_si <= top and c.to_depth_si >= bottom), key=lambda c: c.od_si
        )
        details = {"from_depth_si": top, "to_depth_si": bottom, "engine": "wellbore.multi_annulus_capacity"}
        if len(active_holes) != 1:
            raise EngineInputInvalid(
                "exactly one declared hole boundary must cover every interval", details=details
            )
        hole = active_holes[0]
        order = [c.string_id for c in active_tubes]
        shared = set(previous_order) & set(order)
        if [item for item in previous_order if item in shared] != [item for item in order if item in shared]:
            raise EngineInputInvalid("continuing strings cannot exchange radial order", details=details)
        previous_order = order
        for inner, outer in pairwise(active_tubes):
            if outer.id_si is None or inner.od_si >= outer.id_si:
                raise EngineInputInvalid(
                    "tubulars do not fit in strictly nested radial order",
                    details={**details, "inner": inner.component_id, "outer": outer.component_id},
                )
        if active_tubes and active_tubes[-1].od_si >= hole.od_si:
            raise EngineInputInvalid("outer tubular does not fit within the declared hole", details=details)
        length = bottom - top
        if active_tubes:
            innermost = active_tubes[0]
            core += math.pi / 4 * innermost.id_si**2 * length  # type: ignore[operator]
            pairs = [(a, b, b.id_si) for a, b in pairwise(active_tubes)] + [
                (active_tubes[-1], hole, hole.od_si)
            ]
        else:
            # A declared empty bore is represented explicitly, rather than silently omitted.
            pairs = [(None, hole, hole.od_si)]
        for inner, outer, bore in pairs:
            inner_id = inner.string_id if inner else "axis"
            outer_id = outer.string_id
            aid = f"{inner_id}::{outer_id}"
            inner_od = inner.od_si if inner else 0.0
            area = math.pi / 4 * (bore**2 - inner_od**2)  # type: ignore[operator]
            volume = area * length
            totals[aid] = totals.get(aid, 0.0) + volume
            segments.append(
                AnnulusSegment(
                    annulus_id=aid,
                    inner_string_id=inner_id,
                    outer_string_id=outer_id,
                    inner_component_id=inner.component_id if inner else None,
                    outer_component_id=outer.component_id,
                    from_depth_si=top,
                    to_depth_si=bottom,
                    inner_od_si=inner_od,
                    outer_bore_si=bore,
                    capacity_si=area,
                    volume_si=volume,
                )
            )
    stage_results = []
    for stage in inputs.cement_stages:
        parts = [
            s
            for s in segments
            if s.annulus_id == stage.annulus_id
            and s.from_depth_si < stage.to_depth_si
            and s.to_depth_si > stage.from_depth_si
        ]
        covered = sum(
            min(s.to_depth_si, stage.to_depth_si) - max(s.from_depth_si, stage.from_depth_si) for s in parts
        )
        if not math.isclose(covered, stage.to_depth_si - stage.from_depth_si, rel_tol=1e-12, abs_tol=1e-9):
            raise EngineInputInvalid(
                "cement stage interval is not fully covered by the selected annulus",
                details={"stage_id": stage.stage_id, "annulus_id": stage.annulus_id},
            )
        volume = sum(
            s.capacity_si
            * (min(s.to_depth_si, stage.to_depth_si) - max(s.from_depth_si, stage.from_depth_si))
            for s in parts
        )
        stage_results.append(
            CementStageResult(
                stage_id=stage.stage_id,
                annulus_id=stage.annulus_id,
                from_depth_si=stage.from_depth_si,
                to_depth_si=stage.to_depth_si,
                geometry_volume_si=volume,
                excess_fraction=stage.excess_fraction,
                excess_volume_si=volume * stage.excess_fraction,
                required_slurry_volume_si=volume * (1 + stage.excess_fraction),
                basis=stage.basis,
                spacer_volume_si=stage.spacer_volume_si,
                displacement_volume_si=stage.displacement_volume_si,
            )
        )
    component_volumes = []
    for c in tubes:
        length = c.to_depth_si - c.from_depth_si
        inside = math.pi / 4 * c.id_si**2  # type: ignore[operator]
        outside = math.pi / 4 * c.od_si**2
        component_volumes.append(
            ComponentVolume(
                component_id=c.component_id,
                string_id=c.string_id,
                from_depth_si=c.from_depth_si,
                to_depth_si=c.to_depth_si,
                internal_capacity_si=inside,
                external_area_si=outside,
                wall_area_si=outside - inside,
                wall_volume_si=(outside - inside) * length,
                internal_volume_si=inside * length,
            )
        )
    assumptions = [
        "caller declares the concentric component list complete; status and sources are not independently verified",
        "hole diameter is the declared nominal or measured value, not an inferred bit diameter",
        "cross sections use measured length; no eccentricity, tool joints, washout, hardware, pressure or temperature effects",
        "component internal volumes overlap other radial spaces and must not be summed into fluid total",
        "annuli are geometric spaces, not proof of hydraulic connectivity or cement placement",
        "cement slurry is geometric annular volume plus explicitly stated excess; spacer and displacement are entered values, not placement or pressure design",
    ]
    annular = sum(totals.values())
    output = PhysicalCapacityOutput(
        cement_stages=stage_results,
        annulus_segments=segments,
        annulus_totals=[AnnulusTotal(annulus_id=k, volume_si=v) for k, v in sorted(totals.items())],
        components=component_volumes,
        total_annular_volume_si=annular,
        innermost_flow_volume_si=core,
        total_fluid_volume_si=core + annular,
        total_wall_displacement_si=sum(c.wall_volume_si for c in component_volumes),
        assumptions=assumptions,
    )
    return EngineResult(outputs=output, assumptions_applied=assumptions)


SPEC = EngineSpec(
    key="wellbore.multi_annulus_capacity",
    name="Segmented concentric physical capacity",
    version="1.0.0",
    domain_pack="Hydraulics Pack",
    category="hydraulics",
    summary="Independent geometric spaces between declared concentric strings and the bore.",
    inputs_model=PhysicalCapacityInput,
    outputs_model=PhysicalCapacityOutput,
    consumes=("wellbore.geometry", "drillstring.assembly"),
    produces=("wellbore.volumes",),
    assumptions=("complete caller-declared concentric geometry", "measured depth used as length"),
    limitations=(
        "nominal geometric screening, not field validation",
        "no tool joints, eccentricity, cement placement or hydraulic connectivity",
        "no pressures or TVD",
    ),
    references=("circular and annular cross-sectional geometry",),
    tags=("geometry", "capacity", "multi-annulus"),
    validation_status="formula_derived",
    action_level="L1",
)
register_engine(FunctionEngine(SPEC, compute_physical_capacity))
