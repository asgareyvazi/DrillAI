"""Source-linked program drafts from declared well-section and trajectory design data.

This is a snapshot of a limited basis, not a complete well design or a field verification.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from drillai.core.errors import ValidationFailed
from drillai.core.serialization import content_hash
from drillai.db.models import EngineRun, Trajectory, WellSection

# The selected fields are planned values. Actual depths, casing, pressure and other disciplines
# are not implicitly converted into a program or represented as calculated design results.
_FIELDS = {
    "hole_diameter": ("hole_diameter_si", "length", "m"),
    "planned_md_from": ("planned_top_md_si", "length", "m"),
    "planned_md_to": ("planned_bottom_md_si", "length", "m"),
    "mud_density_min": ("mud_weight_min_si", "density", "kg/m3"),
    "mud_density_max": ("mud_weight_max_si", "density", "kg/m3"),
}
_EXTRA_FIELDS = (
    "casing_od_si", "casing_top_md_si", "casing_shoe_md_si", "casing_weight_si", "casing_grade",
    "casing_connection", "cement_planned_top_md_si", "pore_pressure_gradient_si", "fracture_gradient_si",
    "pressure_source",
)
# A source reference is a necessary authoring check, never proof that a discipline is adequate.
REQUIRED_DESIGN_BASIS = (
    "geology", "pressure_window", "casing", "trajectory", "bha", "mud", "hydraulics", "cementing", "well_control",
)


def missing_design_basis(payload: dict[str, Any]) -> list[str]:
    basis = payload.get("design_basis") or []
    snapshot = payload.get("design_snapshot") or {}
    missing = []
    for discipline in REQUIRED_DESIGN_BASIS:
        topic = f"well_design_{discipline}"
        resolved = any(item.get("topic") == topic and item.get("basis") == "reported"
                       and item.get("source_references") for item in basis)
        if discipline == "trajectory" and snapshot.get("trajectory_id"):
            resolved = resolved or any(item.get("topic") == "planned_trajectory_snapshot"
                                       and item.get("basis") == "reported" and item.get("source_references")
                                       for item in basis)
        if not resolved:
            missing.append(discipline)
    return missing


def unresolved_design_basis(discipline: str) -> dict[str, Any]:
    return {"topic": f"well_design_{discipline}", "statement": f"{discipline.replace('_', ' ')} basis has not been supplied.",
            "basis": "unknown", "reason": "A source-linked engineering basis must be supplied and independently reviewed."}


def section_material(sections: list[WellSection]) -> list[dict[str, Any]]:
    return [{"id": s.id, "sequence": s.sequence, "name": s.name,
             **{column: getattr(s, column) for column, _, _ in _FIELDS.values()},
             **{column: getattr(s, column) for column in _EXTRA_FIELDS}} for s in sections]


def section_design_basis(section: dict[str, Any]) -> dict[str, Any]:
    """Report only explicitly declared casing and pressure values, without deriving limits."""
    labels = (
        ("casing_od_si", "casing OD", "m"), ("casing_top_md_si", "casing top MD", "m"),
        ("casing_shoe_md_si", "casing shoe MD", "m"), ("casing_weight_si", "casing linear mass", "kg/m"),
        ("casing_grade", "casing grade", ""), ("casing_connection", "connection", ""),
        ("cement_planned_top_md_si", "planned cement top MD", "m"),
        ("pore_pressure_gradient_si", "pore-pressure gradient", "Pa/m"),
        ("fracture_gradient_si", "fracture gradient", "Pa/m"), ("pressure_source", "pressure source", ""),
    )
    entries = [f"{label}: {section[key]}{' ' + unit if unit else ''}" for key, label, unit in labels
               if section.get(key) is not None]
    return {
        "topic": f"well_section_design:{section['id']}",
        "statement": "; ".join(entries) if entries else "No casing, cement top or pressure-gradient details declared for this section.",
        "basis": "assumption",
        "reason": "Values are copied from section master data and have not been independently verified or used for a casing, cementing or pressure-window calculation.",
        "source_references": [],
    }


def declared_quantity(section: WellSection, field: str) -> dict[str, Any]:
    column, dimension, unit = _FIELDS[field]
    value = getattr(section, column)
    if value is None:
        return {"state": "unknown", "dimension": dimension,
                "reason": "Not declared in the well section master data."}
    return {"state": "known", "dimension": dimension, "value": value, "unit": unit,
            "source_kind": "well_section", "source_ref": section.id}


def declared_program_section(section: WellSection, sequence: int) -> dict[str, Any]:
    result: dict[str, Any] = {"sequence": sequence, "name": section.name, "section_id": section.id}
    for field in ("hole_diameter", "planned_md_from", "planned_md_to"):
        result[field] = declared_quantity(section, field)
    if section.mud_weight_min_si is not None or section.mud_weight_max_si is not None:
        for field in ("mud_density_min", "mud_density_max"):
            result[field] = declared_quantity(section, field)
    return result


def trajectory_basis(trajectory: Trajectory, run: EngineRun) -> dict[str, Any]:
    outputs = run.outputs or {}
    return {
        "topic": "planned_trajectory_snapshot",
        "statement": (f"Planned trajectory {trajectory.name}, revision {trajectory.version}: "
                      f"MD {outputs['total_md_si']:.9g} m, TVD {outputs['total_tvd_si']:.9g} m "
                      f"in datum {outputs['datum']}; azimuth frame {outputs['azimuth_reference']} "
                      f"({outputs['azimuth_reference_id']})."),
        "basis": "reported",
        "reason": None,
        "source_references": [{"kind": "engine_run", "id": run.id}],
    }


async def load_design_sources(session: AsyncSession, org_id: str, wellbore_id: str,
                              trajectory_id: str | None) -> tuple[list[WellSection], Trajectory | None, EngineRun | None]:
    sections = list((await session.execute(select(WellSection).where(
        WellSection.org_id == org_id, WellSection.wellbore_id == wellbore_id,
    ).order_by(WellSection.sequence, WellSection.id))).scalars().all())
    if not sections or len(sections) > 100:
        raise ValidationFailed("well-design draft requires between one and 100 declared well sections")
    trajectory = None
    run = None
    if trajectory_id:
        trajectory = (await session.execute(select(Trajectory).where(
            Trajectory.org_id == org_id, Trajectory.wellbore_id == wellbore_id, Trajectory.id == trajectory_id,
        ))).scalar_one_or_none()
        if not trajectory or not trajectory.is_current or trajectory.kind not in {"plan", "design", "proposed", "revised"}:
            raise ValidationFailed("select a current planned or design trajectory from this wellbore")
        run = (await session.execute(select(EngineRun).where(
            EngineRun.org_id == org_id, EngineRun.id == trajectory.engine_run_id,
            EngineRun.engine_key == "trajectory.minimum_curvature", EngineRun.wellbore_id == wellbore_id,
        ))).scalar_one_or_none()
        if not run or run.status != "succeeded" or not run.is_feasible:
            raise ValidationFailed("the selected trajectory requires a feasible persisted minimum-curvature calculation")
        if not all(key in (run.outputs or {}) for key in (
            "total_md_si", "total_tvd_si", "datum", "azimuth_reference", "azimuth_reference_id",
        )):
            raise ValidationFailed("the selected trajectory has incomplete calculated output")
    return sections, trajectory, run


def make_snapshot(wellbore_id: str, sections: list[WellSection], trajectory: Trajectory | None,
                  run: EngineRun | None) -> dict[str, Any]:
    return {"wellbore_id": wellbore_id, "section_ids": [s.id for s in sections],
            "section_details": section_material(sections), "source_hash": content_hash(section_material(sections)),
            "trajectory_id": trajectory.id if trajectory else None,
            "trajectory_engine_run_id": run.id if run else None}


def sections_match_payload(sections: list[WellSection], payload: dict[str, Any]) -> bool:
    declared = payload.get("sections") or []
    if [x.get("section_id") for x in declared] != [s.id for s in sections]:
        return False
    for section, row in zip(sections, declared, strict=True):
        expected = declared_program_section(section, row.get("sequence", 0))
        for field in _FIELDS:
            original = expected.get(field)
            actual = row.get(field)
            if original is None or original["state"] == "unknown":
                # Missing master data may be supplied independently in the program, but never
                # attributed to the master section that does not contain that value.
                if isinstance(actual, dict) and actual.get("source_kind") == "well_section":
                    return False
                if original is not None and not isinstance(actual, dict):
                    return False
            elif not isinstance(actual, dict) or actual.get("state") != "known" or (
                actual.get("value_si") != original["value"] or actual.get("source_kind") != "well_section"
                or actual.get("source_ref") != section.id
            ):
                return False
    return True
