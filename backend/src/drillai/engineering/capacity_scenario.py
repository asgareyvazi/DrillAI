"""Explicit section geometry for a limited, unlined program capacity scenario.

This is not a casing or well-design model. No dimensions or interval transitions are inferred.
"""

from __future__ import annotations

from typing import Any

from drillai.core.errors import ValidationFailed
from drillai.core.serialization import content_hash
from drillai.units.registry import convert, get_unit


def capacity_input_basis_hash(payload: dict[str, Any]) -> str:
    """Fingerprint entered geometry, units and source references, independent of author timestamps."""
    sections = []
    for section in payload.get("sections") or []:
        inputs = {}
        for key in ("hole_diameter", "planned_md_from", "planned_md_to"):
            quantity = section.get(key) or {}
            unit = quantity.get("unit")
            inputs[key] = {name: quantity.get(name) for name in ("state", "dimension", "value", "source_kind", "source_ref", "reason")}
            inputs[key]["unit"] = get_unit(unit).symbol if unit else None
        sections.append({"sequence": section.get("sequence"), "section_id": section.get("section_id"),
                         "source_references": section.get("source_references") or [], "inputs": inputs})
    return content_hash({"schema": "declared-program-capacity-inputs.v1", "sections": sections})


def generated_capacity_basis(section_count: int, outputs: dict[str, Any], run_id: str) -> dict[str, Any]:
    """Canonical generated statement; not a measured fact or operating instruction."""
    return {
        "topic": "single_section_capacity_scenario" if section_count == 1 else "multi_section_capacity_scenario",
        "statement": (
            f"Declared unlined surface-to-bottom geometry ({section_count} section(s), uniform string): calculated annular volume "
            f"{outputs['annulus_volume_si']:.9g} m3 and string volume "
            f"{outputs['string_volume_si']:.9g} m3. This is a scenario, not field verification."
        ),
        "basis": "assumption",
        "reason": "Unlined section geometry, uniform string and operator-entered dimensions are scenario assumptions, not independently verified field evidence.",
        "source_references": [{"kind": "engine_run", "id": run_id}],
    }


def legacy_generated_capacity_basis(outputs: dict[str, Any], run_id: str) -> dict[str, Any]:
    """Recognize the exact pre-multisection generated statement, not user-authored entries."""
    return {
        "topic": "single_section_capacity_scenario",
        "statement": (
            f"Declared uniform surface-to-bottom geometry: calculated annular volume "
            f"{outputs['annulus_volume_si']:.9g} m3 and string volume "
            f"{outputs['string_volume_si']:.9g} m3. This is a scenario, not field verification."
        ),
        "basis": "assumption",
        "reason": "Uniform geometry and operator-entered dimensions are scenario inputs, not independently verified field evidence.",
        "source_references": [{"kind": "engine_run", "id": run_id}],
    }


def declared_hole_intervals(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize complete, ordered, continuous declared hole intervals to metres."""
    sections = payload.get("sections") or []
    if not sections:
        raise ValidationFailed("capacity draft requires at least one explicitly identified well section")
    holes: list[dict[str, Any]] = []
    seen: set[str] = set()
    previous_bottom = 0.0
    for index, section in enumerate(sections):
        section_id = section.get("section_id")
        if not section_id or section_id in seen:
            raise ValidationFailed("capacity draft requires a distinct master-data section for every interval")
        seen.add(section_id)
        if section.get("sequence") != index + 1:
            raise ValidationFailed("capacity section sequence must follow the declared depth order")
        values = [section.get(key) or {} for key in ("hole_diameter", "planned_md_from", "planned_md_to")]
        if any(q.get("state") != "known" or q.get("dimension") != "length" for q in values):
            raise ValidationFailed("capacity draft requires known length values for every hole diameter and section MD bound")
        hole, top, bottom = (convert(float(q["value"]), q["unit"], "m") for q in values)
        if hole <= 0 or top != previous_bottom or bottom <= top:
            raise ValidationFailed("capacity sections must be positive, ordered and exactly contiguous from zero MD, without gaps or overlaps")
        holes.append({"kind": "hole", "name": section_id, "from_depth_si": top, "to_depth_si": bottom, "od_si": hole})
        previous_bottom = bottom
    return holes
