"""Concentric, laminar Newtonian circulation along one explicitly declared return annulus.

Steady fully-developed incompressible Newtonian flow: Hagen–Poiseuille in circular pipe
and the exact concentric annular solution of the axial Navier–Stokes equation with
no-slip walls (e.g. Bird, Stewart and Lightfoot, Transport Phenomena, laminar flow in
an annulus). This is a narrow screening model, not a complete drilling-hydraulics model.
"""

from __future__ import annotations

import math
from itertools import pairwise
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from drillai.core.errors import EngineInputInvalid
from drillai.engines.contract import EngineResult, EngineSpec, FunctionEngine
from drillai.engines.multi_annulus import PhysicalCapacityInput, compute_physical_capacity
from drillai.engines.registry import register_engine
from drillai.units.registry import quantity_field


class SurveyPoint(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    md_si: float = quantity_field(..., "m", ge=0)
    tvd_si: float = quantity_field(..., "m")
    inclination_deg: float = quantity_field(..., "deg", ge=0, le=180)
    azimuth_deg: float = quantity_field(..., "deg", ge=0, lt=360)


class CirculationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    physical: PhysicalCapacityInput
    pipe_string_id: str = Field(min_length=1, max_length=64)
    return_annulus_id: str = Field(min_length=3, max_length=130)
    bit_md_si: float = quantity_field(..., "m", gt=0)
    density_si: float = quantity_field(..., "kg/m3", gt=0)
    viscosity_si: float = quantity_field(..., "Pa.s", gt=0)
    measured_shear_max_per_s: float = quantity_field(..., "1/s", gt=0)
    flow_rate_si: float = quantity_field(..., "m3/s", gt=0)
    discharge_coefficient: float = quantity_field(..., "1", gt=0, le=1)
    total_flow_area_si: float = quantity_field(..., "m2", gt=0)
    surface_loss_si: float = quantity_field(..., "Pa", ge=0)
    survey_datum: Literal["rkb", "msl", "gl", "cf", "derrick_floor"]
    survey: list[SurveyPoint] = Field(min_length=2, max_length=5000)
    continuous_return_declared: Literal[True]
    uniform_bores_declared: Literal[True]
    concentric_declared: Literal[True]

    @model_validator(mode="after")
    def validate_trajectory(self) -> CirculationInput:
        if self.survey[0].md_si != 0 or self.survey[0].tvd_si != 0:
            raise ValueError("survey must start at MD 0 and TVD 0 in its declared datum")
        if any(a.md_si >= b.md_si for a, b in pairwise(self.survey)):
            raise ValueError("survey measured depths must be strictly increasing")
        if self.survey[-1].md_si < self.bit_md_si:
            raise ValueError("survey does not cover bit measured depth")
        if self.return_annulus_id.split("::")[0] != self.pipe_string_id:
            raise ValueError("return annulus must have the circulating string as its inner boundary")
        return self


class FlowInterval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    from_md_si: float
    to_md_si: float
    pipe_component_id: str
    annulus_id: str
    pipe_velocity_si: float
    annular_velocity_si: float
    pipe_reynolds: float
    annular_reynolds_screen: float
    pipe_gradient_si: float
    annular_gradient_si: float
    pipe_loss_si: float
    annular_loss_si: float


class PressurePoint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    md_si: float
    tvd_si: float
    hydrostatic_si: float
    annular_friction_si: float
    annular_pressure_si: float
    ecd_si: float | None


class CirculationOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intervals: list[FlowInterval]
    pressure_profile: list[PressurePoint]
    pipe_loss_si: float
    annular_loss_si: float
    bit_loss_si: float
    surface_loss_si: float
    circulation_pressure_si: float
    nozzle_velocity_si: float
    bit_power_si: float
    bit_ecd_si: float


def _direction(point: SurveyPoint) -> tuple[float, float, float]:
    inc = math.radians(point.inclination_deg)
    az = math.radians(point.azimuth_deg)
    return math.sin(inc) * math.cos(az), math.sin(inc) * math.sin(az), math.cos(inc)


def _tvd_at(md: float, stations: list[SurveyPoint]) -> float:
    """Integrate the minimum-curvature tangent along the station's great-circle arc."""
    for a, b in pairwise(stations):
        if a.md_si <= md <= b.md_si:
            u, v = _direction(a), _direction(b)
            theta = math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(u, v, strict=True)))))
            if math.pi - theta < 1e-8:
                raise EngineInputInvalid("survey contains an antipodal tangent interval")
            fraction = (md - a.md_si) / (b.md_si - a.md_si)
            if theta < 1e-8:
                delta = (md - a.md_si) * u[2]
            else:
                delta = (
                    (b.md_si - a.md_si)
                    * (
                        u[2] * (math.cos((1 - fraction) * theta) - math.cos(theta))
                        + v[2] * (1 - math.cos(fraction * theta))
                    )
                    / (theta * math.sin(theta))
                )
            return a.tvd_si + delta
    raise EngineInputInvalid("survey does not cover a required depth")


def compute_circulation(inputs: CirculationInput) -> EngineResult:
    for a, b in pairwise(inputs.survey):
        predicted = _tvd_at(b.md_si, [a, b])
        if not math.isclose(predicted, b.tvd_si, rel_tol=1e-8, abs_tol=1e-6):
            raise EngineInputInvalid("survey TVD values do not match minimum-curvature station tangents")
    physical = compute_physical_capacity(inputs.physical).outputs
    segments = [s for s in physical.annulus_segments if s.annulus_id == inputs.return_annulus_id]
    pipes = [c for c in inputs.physical.components if c.string_id == inputs.pipe_string_id]
    if not pipes or any(c.kind not in {"drillpipe", "hwdp", "drillcollar"} for c in pipes):
        raise EngineInputInvalid("circulating string must contain only supported straight-bore tubulars")
    bounds = sorted(
        {
            0.0,
            inputs.bit_md_si,
            *(x for c in pipes for x in (c.from_depth_si, c.to_depth_si) if 0 < x < inputs.bit_md_si),
            *(x for s in segments for x in (s.from_depth_si, s.to_depth_si) if 0 < x < inputs.bit_md_si),
            *(s.md_si for s in inputs.survey if 0 < s.md_si < inputs.bit_md_si),
        }
    )
    intervals = []
    profile = [
        PressurePoint(
            md_si=0, tvd_si=0, hydrostatic_si=0, annular_friction_si=0, annular_pressure_si=0, ecd_si=None
        )
    ]
    pipe_total = ann_total = 0.0
    for top, bottom in pairwise(bounds):
        active_pipe = [c for c in pipes if c.from_depth_si <= top and c.to_depth_si >= bottom]
        active_ann = [s for s in segments if s.from_depth_si <= top and s.to_depth_si >= bottom]
        if len(active_pipe) != 1 or len(active_ann) != 1:
            raise EngineInputInvalid(
                "the selected pipe and return annulus must each cover the entire circulation path"
            )
        pipe, ann = active_pipe[0], active_ann[0]
        if ann.inner_component_id != pipe.component_id or pipe.id_si is None:
            raise EngineInputInvalid("selected return annulus does not adjoin the selected pipe component")
        length = bottom - top
        diameter = pipe.id_si
        inner, outer = ann.inner_od_si / 2, ann.outer_bore_si / 2
        if inner <= 0 or (outer - inner) / outer < 0.001:
            raise EngineInputInvalid("annulus is outside the supported concentric numerical range")
        q, rho, mu = inputs.flow_rate_si, inputs.density_si, inputs.viscosity_si
        vp = 4 * q / (math.pi * diameter**2)
        va = q / (math.pi * (outer**2 - inner**2))
        rp = rho * vp * diameter / mu
        ra = rho * va * (2 * (outer - inner)) / mu
        if max(rp, ra) >= 2100:
            raise EngineInputInvalid(
                "pipe or annulus exceeds the conservative laminar Reynolds screening limit"
            )
        factor = outer**4 - inner**4 - (outer**2 - inner**2) ** 2 / math.log(outer / inner)
        if factor <= 0 or not math.isfinite(factor):
            raise EngineInputInvalid("annulus geometry is numerically unstable")
        gp = 128 * mu * q / (math.pi * diameter**4)
        ga = 8 * mu * q / (math.pi * factor)
        max_ann_shear = (
            ga
            / (2 * mu)
            * max(
                abs(inner - (outer**2 - inner**2) / (2 * inner * math.log(outer / inner))),
                abs(outer - (outer**2 - inner**2) / (2 * outer * math.log(outer / inner))),
            )
        )
        if max(8 * vp / diameter, max_ann_shear) > inputs.measured_shear_max_per_s:
            raise EngineInputInvalid("wall shear rate exceeds the measured fluid range")
        pipe_total += gp * length
        ann_total += ga * length
        intervals.append(
            FlowInterval(
                from_md_si=top,
                to_md_si=bottom,
                pipe_component_id=pipe.component_id,
                annulus_id=ann.annulus_id,
                pipe_velocity_si=vp,
                annular_velocity_si=va,
                pipe_reynolds=rp,
                annular_reynolds_screen=ra,
                pipe_gradient_si=gp,
                annular_gradient_si=ga,
                pipe_loss_si=gp * length,
                annular_loss_si=ga * length,
            )
        )
        tvd = _tvd_at(bottom, inputs.survey)
        if tvd <= 0:
            raise EngineInputInvalid("ECD requires positive TVD below the datum")
        hydro = rho * 9.80665 * tvd
        profile.append(
            PressurePoint(
                md_si=bottom,
                tvd_si=tvd,
                hydrostatic_si=hydro,
                annular_friction_si=ann_total,
                annular_pressure_si=hydro + ann_total,
                ecd_si=(hydro + ann_total) / (9.80665 * tvd),
            )
        )
    velocity = inputs.flow_rate_si / inputs.total_flow_area_si
    bit_loss = rho / 2 * (velocity / inputs.discharge_coefficient) ** 2
    result = CirculationOutput(
        intervals=intervals,
        pressure_profile=profile,
        pipe_loss_si=pipe_total,
        annular_loss_si=ann_total,
        bit_loss_si=bit_loss,
        surface_loss_si=inputs.surface_loss_si,
        circulation_pressure_si=pipe_total + ann_total + bit_loss + inputs.surface_loss_si,
        nozzle_velocity_si=velocity,
        bit_power_si=bit_loss * inputs.flow_rate_si,
        bit_ecd_si=profile[-1].ecd_si,
    )
    return EngineResult(
        outputs=result,
        assumptions_applied=[
            "Explicitly declared continuous single return annulus; no cross-annulus communication is inferred.",
            "Fully developed, concentric, incompressible Newtonian laminar flow; uniform bore components.",
            "No tool joints, eccentricity, motor restrictions, transient flow, temperature or pressure corrections.",
            "Minimum-curvature tangent interpolation, datum pressure zero; ECD includes annular friction only.",
            "The Newtonian fit is extrapolated below the minimum measured shear rate towards zero.",
            "Bit loss uses caller-declared TFA and discharge coefficient; surface loss is explicitly supplied.",
        ],
        warnings=["A Reynolds screen does not establish field applicability or a turbulent solution."],
    )


SPEC = EngineSpec(
    key="hydraulics.concentric_circulation",
    name="Concentric laminar circulation screening",
    version="1.0.0",
    domain_pack="Hydraulics Pack",
    category="hydraulics",
    summary="Single explicitly connected concentric Newtonian circulation path.",
    inputs_model=CirculationInput,
    outputs_model=CirculationOutput,
    consumes=("wellbore.geometry", "drillstring.assembly", "mud.properties", "trajectory.stations"),
    produces=("hydraulics.profile",),
    assumptions=("steady concentric fully developed Newtonian flow",),
    limitations=("laminar only; no motor, tool joint, eccentricity or thermal model", "not field qualified"),
    references=("Bird, Stewart and Lightfoot, Transport Phenomena, laminar annular flow",),
    tags=("circulation", "ecd", "laminar"),
    validation_status="formula_derived",
    action_level="L1",
)
register_engine(FunctionEngine(SPEC, compute_circulation))
