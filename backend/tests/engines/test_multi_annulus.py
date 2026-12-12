"""Analytical vectors for declared concentric geometry, not field validation."""

import math

import pytest

from drillai.core.errors import EngineInputInvalid


def component(cid, string, kind, top, bottom, od, inner=None):
    result = {
        "component_id": cid,
        "string_id": string,
        "kind": kind,
        "name": cid,
        "status": "planned",
        "from_depth_si": top,
        "to_depth_si": bottom,
        "od_si": od,
        "diameter_basis": "nominal",
    }
    if inner is not None:
        result["id_si"] = inner
    return result


def geometry():
    return [
        component("h", "hole", "hole", 0, 1000, 0.4),
        component("c", "surface", "casing", 0, 800, 0.30, 0.27),
        component("l", "liner", "liner", 600, 1000, 0.20, 0.18),
        component("t", "tieback", "tieback", 0, 600, 0.20, 0.18),
        component("d", "drillstring", "drillpipe", 0, 1000, 0.10, 0.08),
    ]


def test_segmented_liner_tieback_independent_volume_partition(engines):
    _, result = engines.execute(
        "wellbore.multi_annulus_capacity", {"components": geometry(), "geometry_complete_declared": True}
    )
    out = result.outputs
    totals = {x.annulus_id: x.volume_si for x in out.annulus_totals}
    assert totals["drillstring::tieback"] == pytest.approx(math.pi / 4 * (0.18**2 - 0.1**2) * 600)
    assert totals["drillstring::liner"] == pytest.approx(math.pi / 4 * (0.18**2 - 0.1**2) * 400)
    assert totals["tieback::surface"] == pytest.approx(math.pi / 4 * (0.27**2 - 0.2**2) * 600)
    assert totals["liner::surface"] == pytest.approx(math.pi / 4 * (0.27**2 - 0.2**2) * 200)
    assert totals["liner::hole"] == pytest.approx(math.pi / 4 * (0.4**2 - 0.2**2) * 200)
    assert totals["surface::hole"] == pytest.approx(math.pi / 4 * (0.4**2 - 0.3**2) * 800)
    assert out.innermost_flow_volume_si == pytest.approx(math.pi / 4 * 0.08**2 * 1000)
    assert out.total_fluid_volume_si + out.total_wall_displacement_si == pytest.approx(
        math.pi / 4 * 0.4**2 * 1000
    )
    assert {(s.from_depth_si, s.to_depth_si) for s in out.annulus_segments} == {
        (0, 600),
        (600, 800),
        (800, 1000),
    }


def test_stopped_string_and_empty_bore_are_distinct(engines):
    elements = [
        component("h", "hole", "hole", 0, 100, 0.3),
        component("p", "pipe", "drillpipe", 0, 40, 0.1, 0.08),
    ]
    _, result = engines.execute(
        "wellbore.multi_annulus_capacity", {"components": elements, "geometry_complete_declared": True}
    )
    assert {x.annulus_id for x in result.outputs.annulus_totals} == {"pipe::hole", "axis::hole"}
    assert result.outputs.total_fluid_volume_si + result.outputs.total_wall_displacement_si == pytest.approx(
        math.pi / 4 * 0.3**2 * 100
    )


@pytest.mark.parametrize("kind", ["clearance", "gap", "duplicate", "overlap", "order"])
def test_invalid_physical_geometry_fails_closed(engines, kind):
    parts = geometry()
    if kind == "clearance":
        parts[1]["id_si"] = 0.19
    if kind == "gap":
        parts[0]["from_depth_si"] = 1
    if kind == "duplicate":
        parts[1]["component_id"] = "h"
    if kind == "overlap":
        parts[3]["string_id"] = "liner"
        parts[3]["to_depth_si"] = 700
    if kind == "order":
        parts = [
            component("h", "hole", "hole", 0, 100, 0.6),
            component("a1", "a", "casing", 0, 50, 0.2, 0.18),
            component("a2", "a", "casing", 50, 100, 0.4, 0.36),
            component("b1", "b", "casing", 0, 50, 0.4, 0.36),
            component("b2", "b", "casing", 50, 100, 0.2, 0.18),
        ]
    with pytest.raises(EngineInputInvalid):
        engines.execute(
            "wellbore.multi_annulus_capacity", {"components": parts, "geometry_complete_declared": True}
        )


def test_cement_stage_clips_exact_annulus_and_requires_full_coverage(engines):
    parts = geometry()
    stage = {
        "stage_id": "stage1",
        "annulus_id": "liner::surface",
        "from_depth_si": 650,
        "to_depth_si": 750,
        "excess_fraction": 0.2,
        "basis": "Synthetic stated excess",
    }
    _, result = engines.execute(
        "wellbore.multi_annulus_capacity",
        {"components": parts, "geometry_complete_declared": True, "cement_stages": [stage]},
    )
    item = result.outputs.cement_stages[0]
    assert item.geometry_volume_si == pytest.approx(math.pi / 4 * (0.27**2 - 0.2**2) * 100)
    assert item.required_slurry_volume_si == pytest.approx(item.geometry_volume_si * 1.2)
    assert item.spacer_volume_si is None and item.displacement_volume_si is None
    stage["to_depth_si"] = 900
    with pytest.raises(EngineInputInvalid):
        engines.execute(
            "wellbore.multi_annulus_capacity",
            {"components": parts, "geometry_complete_declared": True, "cement_stages": [stage]},
        )


def test_cement_overlap_and_nonfinite_inputs_rejected(engines):
    from copy import deepcopy

    stage = {"stage_id": "first", "annulus_id": "liner::surface", "from_depth_si": 650,
             "to_depth_si": 750, "excess_fraction": .1, "basis": "stated"}
    other = {**stage, "stage_id": "second", "from_depth_si": 700, "to_depth_si": 775}
    with pytest.raises(EngineInputInvalid):
        engines.execute("wellbore.multi_annulus_capacity", {"components": geometry(), "geometry_complete_declared": True, "cement_stages": [stage, other]})
    parts = deepcopy(geometry())
    parts[0]["od_si"] = float("inf")
    with pytest.raises(EngineInputInvalid):
        engines.execute("wellbore.multi_annulus_capacity", {"components": parts, "geometry_complete_declared": True})
