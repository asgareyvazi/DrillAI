"""Closed-form synthetic vectors for a narrow Newtonian circulation screen."""

import math

import pytest
from tests.engines.test_multi_annulus import component

from drillai.core.errors import EngineInputInvalid


def basis():
    return {
        "physical": {
            "components": [
                component("h", "hole", "hole", 0, 100, 0.3),
                component("p", "pipe", "drillpipe", 0, 100, 0.1, 0.08),
            ],
            "geometry_complete_declared": True,
        },
        "pipe_string_id": "pipe",
        "return_annulus_id": "pipe::hole",
        "bit_md_si": 100,
        "density_si": 1000,
        "viscosity_si": 0.1,
        "measured_shear_max_per_s": 1000,
        "flow_rate_si": 0.0001,
        "discharge_coefficient": 0.95,
        "total_flow_area_si": 0.0004,
        "surface_loss_si": 0,
        "survey_datum": "rkb",
        "survey": [
            {"md_si": 0, "tvd_si": 0, "inclination_deg": 0, "azimuth_deg": 0},
            {"md_si": 100, "tvd_si": 100, "inclination_deg": 0, "azimuth_deg": 0},
        ],
        "continuous_return_declared": True,
        "uniform_bores_declared": True,
        "concentric_declared": True,
    }


def test_circular_and_annular_pressure_and_ecd_reference(engines):
    data = basis()
    _, result = engines.execute("hydraulics.concentric_circulation", data)
    out = result.outputs
    mu, q, length = 0.1, 0.0001, 100
    pipe = 128 * mu * q * length / (math.pi * 0.08**4)
    ro, ri = 0.15, 0.05
    annulus = 8 * mu * q * length / (math.pi * (ro**4 - ri**4 - (ro**2 - ri**2) ** 2 / math.log(ro / ri)))
    bit = 1000 / 2 * (q / (0.95 * 0.0004)) ** 2
    assert out.pipe_loss_si == pytest.approx(pipe)
    assert out.annular_loss_si == pytest.approx(annulus)
    assert out.bit_loss_si == pytest.approx(bit)
    assert out.circulation_pressure_si == pytest.approx(pipe + annulus + bit)
    assert out.bit_ecd_si == pytest.approx(1000 + annulus / (9.80665 * 100))
    assert out.pressure_profile[0].ecd_si is None


@pytest.mark.parametrize(
    "change", ["turbulent", "wrong_annulus", "missing_survey", "wrong_tvd", "missing_pipe"]
)
def test_unsupported_or_incomplete_path_rejected(engines, change):
    data = basis()
    if change == "turbulent":
        data["flow_rate_si"] = 1
    if change == "wrong_annulus":
        data["return_annulus_id"] = "pipe::missing"
    if change == "missing_survey":
        data["survey"][-1]["md_si"] = 50
    if change == "wrong_tvd":
        data["survey"][-1]["tvd_si"] = 80
    if change == "missing_pipe":
        data["physical"]["components"][1]["to_depth_si"] = 50
    with pytest.raises(EngineInputInvalid):
        engines.execute("hydraulics.concentric_circulation", data)


def test_minimum_curvature_partial_depth_reference(engines):
    """Quarter-circle build: independently integrated TVD is 2L/pi sin(pi*MD/2L)."""
    data = basis()
    data["survey"][1].update(inclination_deg=90, tvd_si=200 / math.pi)
    # Add a geometry boundary at 50 m, forcing an interpolated pressure sample.
    pipe = data["physical"]["components"].pop()
    first, second = dict(pipe), dict(pipe)
    first.update(component_id="p1", to_depth_si=50)
    second.update(component_id="p2", from_depth_si=50)
    data["physical"]["components"].extend([first, second])
    _, result = engines.execute("hydraulics.concentric_circulation", data)
    middle = next(p for p in result.outputs.pressure_profile if p.md_si == 50)
    assert middle.tvd_si == pytest.approx(100 * math.sqrt(2) / math.pi)
    assert result.outputs.pressure_profile[-1].tvd_si == pytest.approx(200 / math.pi)
    assert middle.hydrostatic_si == pytest.approx(1000 * 9.80665 * middle.tvd_si)


def test_outside_measured_shear_range_is_rejected(engines):
    data = basis()
    data["measured_shear_max_per_s"] = 0.01
    with pytest.raises(EngineInputInvalid, match="shear rate exceeds"):
        engines.execute("hydraulics.concentric_circulation", data)
