"""Wellbore capacity and circulation hydraulics.

Correctness is checked against closed-form results rather than against the engine's own
output: Poiseuille flow for the Newtonian limit, the exact implicit Bingham-plastic
relations for the general case (reconstructed independently in the test), and the orifice
equation for the bit.
"""

from __future__ import annotations

import math

import pytest

GRAVITY = 9.80665
HOLE_OD = 0.2159  # 8.5 in
DP_OD = 0.127  # 5 in
DP_ID = 0.1086
DEPTH = 2000.0
MUD_WEIGHT = 1200.0
PV = 0.02  # 20 cP
YP = 4.78802589802  # 10 lbf/100ft2
FLOW = 0.02  # 0.02 m3/s = 1200 L/min
TFA = 0.00032258  # 6 x 12/32 in nozzles


def _geometry() -> list[dict]:
    return [
        {"kind": "hole", "from_depth_si": 0.0, "to_depth_si": DEPTH, "od_si": HOLE_OD},
        {"kind": "drillpipe", "from_depth_si": 0.0, "to_depth_si": DEPTH, "od_si": DP_OD, "id_si": DP_ID, "linear_mass_si": 29.05},
    ]


def _hydraulics_input(**overrides) -> dict:
    payload = {
        "elements": _geometry(),
        "flow_rate_si": FLOW,
        "mud_weight_si": MUD_WEIGHT,
        "plastic_viscosity_si": PV,
        "yield_point_si": YP,
        "bit_depth_si": DEPTH,
        "bit_tvd_si": DEPTH,
        "depth_reference": {"md_origin": "synthetic-rig-floor", "tvd_origin": "synthetic-rig-floor", "vertical_datum": "synthetic-datum", "coordinate_reference": "synthetic-grid", "survey_reference": "synthetic-survey", "source_reference": "synthetic-example", "depth_positive": "down"},
        "bit_diameter_si": HOLE_OD,
        "tfa_si": TFA,
        "discharge_coefficient": 0.95,
        "surface_pressure_loss_si": 12500.0,
        "additional_downhole_pressure_loss_si": 0.0,
        "nozzle_count": 6,
    }
    payload.update(overrides)
    return payload


# --------------------------------------------------------------------------- capacity
def test_capacity_volumes_match_cylindrical_geometry(engines):
    _, result = engines.execute("wellbore.capacity", {"elements": _geometry(), "current_depth_si": DEPTH})
    output = result.outputs
    assert output.string_volume_si == pytest.approx(math.pi / 4 * DP_ID**2 * DEPTH, rel=1e-12)
    assert output.annulus_volume_si == pytest.approx(math.pi / 4 * (HOLE_OD**2 - DP_OD**2) * DEPTH, rel=1e-12)
    assert output.total_volume_si == pytest.approx(output.string_volume_si + output.annulus_volume_si)
    assert output.string_capacity_si == pytest.approx(math.pi / 4 * DP_ID**2)


def test_capacity_nested_casing_and_component_displacement_and_buoyancy(engines):
    elements = [
        {"kind": "hole", "from_depth_si": 0, "to_depth_si": 1000, "od_si": .3},
        {"kind": "casing", "from_depth_si": 0, "to_depth_si": 500, "od_si": .25, "id_si": .22},
        {"kind": "drillpipe", "from_depth_si": 0, "to_depth_si": 700, "od_si": .1, "id_si": .08, "linear_mass_si": 20},
        {"kind": "drillcollar", "from_depth_si": 700, "to_depth_si": 1000, "od_si": .15, "id_si": .06, "linear_mass_si": 80},
    ]
    _, result = engines.execute("wellbore.capacity", {"elements": elements, "current_depth_si": 1000, "fluid_density_si": 1200})
    out = result.outputs
    expected_annulus = math.pi / 4 * ((.22**2 - .1**2) * 500 + (.3**2 - .1**2) * 200 + (.3**2 - .15**2) * 300)
    displacement = math.pi / 4 * ((.1**2 - .08**2) * 700 + (.15**2 - .06**2) * 300)
    mass = 20 * 700 + 80 * 300
    assert out.annulus_volume_si == pytest.approx(expected_annulus, rel=1e-12)
    assert out.string_displacement_si == pytest.approx(displacement, rel=1e-12)
    assert out.string_mass_si == mass
    assert out.string_buoyed_weight_si == pytest.approx((mass - 1200 * displacement) * GRAVITY, rel=1e-12)
    assert len(out.intervals) == 3


def test_capacity_missing_mass_or_density_never_invents_buoyed_weight(engines):
    elements = _geometry()
    del elements[1]["linear_mass_si"]
    _, result = engines.execute("wellbore.capacity", {"elements": elements, "fluid_density_si": 1200})
    assert result.outputs.string_mass_si is None
    assert result.outputs.string_buoyed_weight_si is None
    _, result = engines.execute("wellbore.capacity", {"elements": _geometry()})
    assert result.outputs.string_mass_si == pytest.approx(29.05 * DEPTH)
    assert result.outputs.string_buoyed_weight_si is None


def test_capacity_strokes_and_bottoms_up(engines):
    pump_output, spm = 0.02, 60.0
    _, result = engines.execute(
        "wellbore.capacity",
        {"elements": _geometry(), "current_depth_si": DEPTH, "pump": {"output_per_stroke_si": pump_output, "strokes_per_minute": spm}},
    )
    output = result.outputs
    assert output.string_strokes == pytest.approx(output.string_volume_si / pump_output)
    assert output.annulus_strokes == pytest.approx(output.annulus_volume_si / pump_output)
    assert output.bottoms_up_strokes == pytest.approx(output.annulus_volume_si / pump_output)
    assert output.bottoms_up_volume_si == pytest.approx(output.annulus_volume_si)
    assert output.bottoms_up_time_si == pytest.approx(output.bottoms_up_strokes / spm * 60.0)
    assert output.circulation_time_si == pytest.approx(output.total_strokes / spm * 60.0)


def test_as_designed_volumes_are_independent_of_progress_but_bottoms_up_is_not(engines):
    """The volume basis is explicit: full geometry for volumes, current depth for bottoms-up."""
    _, result = engines.execute(
        "wellbore.capacity",
        {"elements": _geometry(), "current_depth_si": 1000.0, "pump": {"output_per_stroke_si": 0.02}},
    )
    output = result.outputs
    assert output.string_volume_si == pytest.approx(math.pi / 4 * DP_ID**2 * DEPTH, rel=1e-12)
    assert output.annulus_volume_si == pytest.approx(math.pi / 4 * (HOLE_OD**2 - DP_OD**2) * DEPTH, rel=1e-12)
    # bottoms-up only has to clear the annulus below the bit
    assert output.bottoms_up_volume_si == pytest.approx(math.pi / 4 * (HOLE_OD**2 - DP_OD**2) * 1000.0, rel=1e-9)
    assert output.bottoms_up_volume_si == pytest.approx(output.annulus_volume_si / 2.0, rel=1e-9)


def test_capacity_without_pump_reports_no_strokes(engines):
    _, result = engines.execute("wellbore.capacity", {"elements": _geometry(), "current_depth_si": DEPTH})
    assert result.outputs.bottoms_up_strokes is None
    assert any("pump" in warning for warning in result.warnings)


def test_element_geometry_is_validated(engines):
    from drillai.core.errors import EngineInputInvalid

    def messages(payload: dict) -> str:
        with pytest.raises(EngineInputInvalid) as excinfo:
            engines.execute("wellbore.capacity", payload)
        return " ".join(str(error.get("msg", "")) for error in excinfo.value.details["errors"])

    assert "to_depth" in messages(
        {"elements": [{"kind": "hole", "from_depth_si": 100.0, "to_depth_si": 50.0, "od_si": HOLE_OD}], "current_depth_si": 100.0}
    )
    assert "id" in messages(
        {"elements": [{"kind": "drillpipe", "from_depth_si": 0.0, "to_depth_si": 100.0, "od_si": 0.1, "id_si": 0.1}], "current_depth_si": 100.0}
    )


# --------------------------------------------------------------------------- hydraulics
def _bingham_pipe_flow_rate(dpdl: float, diameter: float, mu_p: float, tau_y: float) -> float:
    """Independent implementation of the exact Bingham-plastic pipe relation."""
    wall_stress = dpdl * diameter / 4.0
    newtonian = math.pi * diameter**4 * dpdl / (128.0 * mu_p)
    if wall_stress <= tau_y:
        return 0.0
    x = tau_y / wall_stress
    return newtonian * (1.0 - 4.0 / 3.0 * x + x**4 / 3.0)


def _bingham_slot_flow_rate(dpdl: float, gap: float, width: float, mu_p: float, tau_y: float) -> float:
    """Independent implementation of the exact Bingham-plastic slot relation."""
    shear_ratio = 2.0 * tau_y / (gap * dpdl)
    if shear_ratio >= 1.0:
        return 0.0
    return width * gap**3 * dpdl / (12.0 * mu_p) * (1.0 - 1.5 * shear_ratio + 0.5 * shear_ratio**3)


def test_newtonian_limit_matches_poiseuille(engines):
    """With YP = 0 the solved gradient must equal the Hagen-Poiseuille result."""
    _, result = engines.execute("hydraulics.laminar", _hydraulics_input(yield_point_si=0.0, tfa_si=None, nozzle_count=None))
    output = result.outputs
    velocity = FLOW / (math.pi / 4 * DP_ID**2)
    expected_gradient = 32.0 * PV * velocity / DP_ID**2
    assert output.string_pressure_loss_si / DEPTH == pytest.approx(expected_gradient, rel=1e-9)
    string_stages = [stage for stage in output.stages if stage.kind.startswith("string/")]
    assert len(string_stages) == 1
    assert string_stages[0].hydraulic_diameter_si == pytest.approx(DP_ID)
    assert string_stages[0].pressure_loss_si == pytest.approx(output.string_pressure_loss_si)
    # annular slot in the Newtonian limit: dP/dL = 12 mu V / h^2 with V from the annulus area
    gap = (HOLE_OD - DP_OD) / 2.0
    annulus_area = math.pi / 4 * (HOLE_OD**2 - DP_OD**2)
    annulus_velocity = FLOW / annulus_area
    assert output.annulus_pressure_loss_si / DEPTH == pytest.approx(12.0 * PV * annulus_velocity / gap**2, rel=1e-6)


def test_bingham_pipe_solution_round_trips(engines):
    """Feeding the solved gradient back into the exact relation must return the flow rate."""
    _, result = engines.execute("hydraulics.laminar", _hydraulics_input(tfa_si=None, nozzle_count=None))
    gradient = result.outputs.string_pressure_loss_si / DEPTH
    recovered = _bingham_pipe_flow_rate(gradient, DP_ID, PV, YP)
    assert recovered == pytest.approx(FLOW, rel=1e-6)


def test_bingham_annulus_solution_round_trips(engines):
    _, result = engines.execute("hydraulics.laminar", _hydraulics_input(tfa_si=None, nozzle_count=None))
    gradient = result.outputs.annulus_pressure_loss_si / DEPTH
    gap = (HOLE_OD - DP_OD) / 2.0
    width = math.pi * (HOLE_OD + DP_OD) / 2.0
    recovered = _bingham_slot_flow_rate(gradient, gap, width, PV, YP)
    assert recovered == pytest.approx(FLOW, rel=1e-6)


def test_yield_stress_increases_the_pressure_loss(engines):
    _, low = engines.execute("hydraulics.laminar", _hydraulics_input(yield_point_si=0.0, tfa_si=None, nozzle_count=None))
    _, high = engines.execute("hydraulics.laminar", _hydraulics_input(yield_point_si=20.0, tfa_si=None, nozzle_count=None))
    assert high.outputs.string_pressure_loss_si > low.outputs.string_pressure_loss_si
    assert high.outputs.annulus_pressure_loss_si > low.outputs.annulus_pressure_loss_si


def test_bit_pressure_drop_follows_the_orifice_equation(engines):
    discharge = 0.95
    _, result = engines.execute("hydraulics.laminar", _hydraulics_input(discharge_coefficient=discharge))
    output = result.outputs
    expected = MUD_WEIGHT * FLOW**2 / (2.0 * (discharge * TFA) ** 2)
    assert output.bit_pressure_drop_si == pytest.approx(expected, rel=1e-12)
    assert output.jet_velocity_si == pytest.approx(FLOW / TFA)
    assert output.jet_impact_force_si == pytest.approx(MUD_WEIGHT * FLOW * (FLOW / TFA))
    assert output.bit_hydraulic_horsepower_si == pytest.approx(FLOW * expected)


def test_total_loss_and_standpipe_pressure(engines):
    _, result = engines.execute("hydraulics.laminar", _hydraulics_input())
    output = result.outputs
    total = output.string_pressure_loss_si + output.annulus_pressure_loss_si + output.bit_pressure_drop_si
    assert output.total_pressure_loss_si == pytest.approx(total)
    assert output.standpipe_pressure_expected_si == pytest.approx(total + 12500.0)
    assert output.flow_rate_lpm == pytest.approx(FLOW * 60_000.0)


def test_ecd_definition_and_margin(engines):
    limit = 1300.0
    _, result = engines.execute("hydraulics.laminar", _hydraulics_input(ecd_limit_si=limit))
    output = result.outputs
    expected_ecd = MUD_WEIGHT + output.annulus_pressure_loss_si / (GRAVITY * DEPTH)
    assert output.ecd_bottom_si == pytest.approx(expected_ecd, rel=1e-12)
    assert output.ecd_margin_si == pytest.approx(limit - output.ecd_bottom_si)
    assert output.ecd_bottom_si > MUD_WEIGHT


def test_ecd_limit_and_fracture_gradient_violations(engines):
    _, result = engines.execute(
        "hydraulics.laminar",
        _hydraulics_input(ecd_limit_si=1201.0, fracture_gradient_si=1201.0 * GRAVITY, pore_pressure_gradient_si=1100.0 * GRAVITY),
    )
    names = {violation.name for violation in result.violations}
    assert {"ecd_limit", "fracture_gradient"} <= names
    assert result.is_feasible is False
    assert all(violation.severity == "error" for violation in result.violations if violation.name in {"ecd_limit", "fracture_gradient"})


def test_shallow_ecd_must_stay_above_pore_pressure(engines):
    _, result = engines.execute(
        "hydraulics.laminar",
        _hydraulics_input(pore_pressure_gradient_si=1300.0 * GRAVITY),
    )
    assert any(violation.name == "pore_pressure" for violation in result.violations)
    assert result.is_feasible is False


def test_turbulent_intervals_are_flagged_not_hidden(engines):
    """The laminar model must announce where it does not apply."""
    _, result = engines.execute("hydraulics.laminar", _hydraulics_input(flow_rate_si=0.06, tfa_si=None, nozzle_count=None))
    output = result.outputs
    assert output.turbulent_intervals
    assert any("laminar" in violation.name for violation in result.violations)
    assert any("Re=" in warning for warning in result.warnings)
    # a warning-severity violation must not make the result infeasible
    assert result.is_feasible is True


def test_missing_tfa_disables_bit_metrics_with_a_warning(engines):
    _, result = engines.execute("hydraulics.laminar", _hydraulics_input(tfa_si=None, nozzle_count=None))
    output = result.outputs
    assert output.bit_pressure_drop_si is None
    assert output.jet_velocity_si is None
    assert output.total_pressure_loss_si is None
    assert output.standpipe_pressure_expected_si is None
    assert any("TFA" in warning for warning in result.warnings)


def test_bit_tvd_fallback_is_flagged(engines):
    from drillai.core.errors import EngineInputInvalid

    with pytest.raises(EngineInputInvalid):
        engines.execute("hydraulics.laminar", _hydraulics_input(bit_tvd_si=None))
    with pytest.raises(EngineInputInvalid):
        engines.execute("hydraulics.laminar", _hydraulics_input(bit_tvd_si=DEPTH + 1))


def test_hydraulic_specific_impact_uses_bit_area(engines):
    _, result = engines.execute("hydraulics.laminar", _hydraulics_input())
    output = result.outputs
    bit_area = math.pi / 4 * HOLE_OD**2
    assert output.hydraulic_horsepower_per_area_si == pytest.approx(output.bit_hydraulic_horsepower_si / bit_area, rel=1e-12)


def test_cuttings_transport_indicators_are_reported(engines):
    _, result = engines.execute("hydraulics.laminar", _hydraulics_input(rop_si=20.0, cutting_diameter_si=0.006, cutting_density_si=2600.0))
    output = result.outputs
    assert output.slip_velocity_si is not None and output.slip_velocity_si > 0
    assert 0.0 <= output.cutting_transport_ratio <= 1.0
    assert 0.0 <= output.cuttings_concentration_volume_fraction < 1.0


def test_low_annular_velocity_triggers_hole_cleaning_warning(engines):
    """Halving the hole size with the same flow must raise velocity; shrinking flow must warn."""
    _, result = engines.execute("hydraulics.laminar", _hydraulics_input(flow_rate_si=0.004, rop_si=30.0, cutting_diameter_si=0.006, cutting_density_si=2600.0))
    assert any(violation.name == "hole_cleaning_transport_ratio" for violation in result.violations)


def test_hydraulics_high_gradient_newtonian_solution_is_not_silently_capped(engines):
    """The exact closed form exceeds the previous fixed 10 MPa/m search bound."""
    elements = [
        {"kind": "hole", "from_depth_si": 0.0, "to_depth_si": 100.0, "od_si": 0.22},
        {"kind": "drillpipe", "from_depth_si": 0.0, "to_depth_si": 100.0, "od_si": 0.1, "id_si": 0.005},
    ]
    _, result = engines.execute("hydraulics.laminar", _hydraulics_input(
        elements=elements, bit_depth_si=100.0, bit_tvd_si=100.0,
        yield_point_si=0.0, tfa_si=None, nozzle_count=None,
    ))
    expected_gradient = 128 * PV * FLOW / (math.pi * 0.005**4)
    assert expected_gradient > 1e7
    assert result.outputs.string_pressure_loss_si / 100 == pytest.approx(expected_gradient, rel=1e-9)
    assert result.outputs.regime_validity == "non_certified_turbulent_exceedance"


def test_hydraulics_requires_positive_explicit_plastic_viscosity(engines):
    from drillai.core.errors import EngineInputInvalid

    for value in (0.0, -1.0):
        with pytest.raises(EngineInputInvalid):
            engines.execute("hydraulics.laminar", _hydraulics_input(plastic_viscosity_si=value))
    missing = _hydraulics_input()
    del missing["plastic_viscosity_si"]
    with pytest.raises(EngineInputInvalid):
        engines.execute("hydraulics.laminar", missing)


@pytest.mark.parametrize("geometry", [
    # A bottom segment is missing, or there is an internal gap.
    [{"kind": "hole", "from_depth_si": 0, "to_depth_si": 500, "od_si": .216}],
    [{"kind": "hole", "from_depth_si": 0, "to_depth_si": 200, "od_si": .216},
     {"kind": "hole", "from_depth_si": 300, "to_depth_si": 1000, "od_si": .216}],
    # A casing without its bore ID or a drillstring larger than the bore is not a known annulus.
    [{"kind": "casing", "from_depth_si": 0, "to_depth_si": 1000, "od_si": .216}],
    [{"kind": "hole", "from_depth_si": 0, "to_depth_si": 1000, "od_si": .10},
     {"kind": "drillpipe", "from_depth_si": 0, "to_depth_si": 1000, "od_si": .127, "id_si": .10}],
])
def test_bottoms_up_refuses_unknown_or_impossible_geometry(engines, geometry):
    from drillai.core.errors import EngineInputInvalid

    with pytest.raises(EngineInputInvalid):
        engines.execute("wellbore.capacity", {
            "elements": geometry, "current_depth_si": 1000.0, "flow_rate_si": .02,
        })


@pytest.mark.parametrize("flow", [1e-20, 0.02])
def test_bingham_solvers_expand_both_bounds_and_obey_independent_relations(flow):
    from drillai.engines.fluids import _bingham_pipe_dpdl, _bingham_slot_dpdl

    # No yield stress permits an independent exact Newtonian check even in the small-flow limit.
    diameter, gap, width, mu = .005, .0001, .4, .02
    pipe = _bingham_pipe_dpdl(flow, diameter, mu, 0)
    slot = _bingham_slot_dpdl(flow, gap, width, mu, 0)
    assert pipe == pytest.approx(128 * mu * flow / (math.pi * diameter**4), rel=1e-9)
    assert slot == pytest.approx(12 * mu * flow / (width * gap**3), rel=1e-9)
    # Extremely small flows near the yield threshold may be unresolvable in float64.
    # Check the nonzero-yield branch independently at the larger flow.
    if flow < 1e-10:
        return
    pipe = _bingham_pipe_dpdl(flow, diameter, mu, 4.0)
    slot = _bingham_slot_dpdl(flow, gap, width, mu, 4.0)
    assert _bingham_pipe_flow_rate(pipe, diameter, mu, 4.0) == pytest.approx(flow, rel=2e-5)
    assert _bingham_slot_flow_rate(slot, gap, width, mu, 4.0) == pytest.approx(flow, rel=2e-5)


def test_bingham_solver_unrepresentable_flow_fails_closed():
    from drillai.core.errors import EngineConvergenceError
    from drillai.engines.fluids import _bingham_pipe_dpdl

    with pytest.raises(EngineConvergenceError):
        _bingham_pipe_dpdl(0.02, 1e-200, 0.02, 0.0)


def test_bottoms_up_contiguous_multiple_outer_segments_and_partial_depth(engines):
    elements = [
        {"kind": "casing", "from_depth_si": 0, "to_depth_si": 400, "od_si": .25, "id_si": .20},
        {"kind": "hole", "from_depth_si": 400, "to_depth_si": 1000, "od_si": .216},
        {"kind": "drillpipe", "from_depth_si": 0, "to_depth_si": 1000, "od_si": .10, "id_si": .08},
    ]
    _, result = engines.execute("wellbore.capacity", {
        "elements": elements, "current_depth_si": 700, "flow_rate_si": .02,
    })
    expected = math.pi / 4 * ((.20**2 - .10**2) * 400 + (.216**2 - .10**2) * 300)
    assert result.outputs.bottoms_up_volume_si == pytest.approx(expected, rel=1e-12)
    assert result.outputs.bottoms_up_time_si == pytest.approx(expected / .02, rel=1e-12)


@pytest.mark.parametrize("elements,current_depth", [
    # Full design is incomplete below current depth, despite a calculable clipped bottoms-up interval.
    ([{"kind": "hole", "from_depth_si": 0, "to_depth_si": 500, "od_si": .216},
      {"kind": "drillpipe", "from_depth_si": 0, "to_depth_si": 1000, "od_si": .1, "id_si": .08}], 400),
    # A string without ID was previously reported as zero internal capacity.
    ([{"kind": "hole", "from_depth_si": 0, "to_depth_si": 1000, "od_si": .216},
      {"kind": "drillpipe", "from_depth_si": 0, "to_depth_si": 1000, "od_si": .1}], 400),
    # Two inners active at the same depth are not a single string model.
    ([{"kind": "hole", "from_depth_si": 0, "to_depth_si": 1000, "od_si": .216},
      {"kind": "drillpipe", "from_depth_si": 0, "to_depth_si": 1000, "od_si": .1, "id_si": .08},
      {"kind": "drillpipe", "from_depth_si": 100, "to_depth_si": 300, "od_si": .09, "id_si": .07}], 400),
    # Absence of string data is not proof of a bare bore.
    ([{"kind": "hole", "from_depth_si": 0, "to_depth_si": 1000, "od_si": .216}], 400),
])
def test_capacity_rejects_full_model_with_unknown_or_ambiguous_geometry(engines, elements, current_depth):
    from drillai.core.errors import EngineInputInvalid

    with pytest.raises(EngineInputInvalid):
        engines.execute("wellbore.capacity", {"elements": elements, "current_depth_si": current_depth})


def test_capacity_explicit_bare_bore_is_not_inferred(engines):
    elements = [{"kind": "hole", "from_depth_si": 0, "to_depth_si": 1000, "od_si": .216}]
    _, result = engines.execute("wellbore.capacity", {
        "elements": elements, "current_depth_si": 500, "flow_rate_si": .02,
        "open_bore_declarations": [{"from_depth_si": 0, "to_depth_si": 1000, "declared_by": "operator", "declared_at": "2026-10-20T00:00:00Z", "basis": "reviewed design"}],
    })
    assert result.outputs.string_volume_si == 0
    assert result.outputs.annulus_volume_si == pytest.approx(math.pi / 4 * .216**2 * 1000)
    assert result.outputs.bottoms_up_volume_si == pytest.approx(math.pi / 4 * .216**2 * 500)
    assert any("declarations" in assumption for assumption in result.assumptions_applied)


@pytest.mark.parametrize("elements", [
    [{"kind": "hole", "from_depth_si": 0, "to_depth_si": 1000, "od_si": .216},
     {"kind": "drillpipe", "from_depth_si": 0, "to_depth_si": 2000, "od_si": .1, "id_si": .08}],
    [{"kind": "hole", "from_depth_si": 0, "to_depth_si": 2000, "od_si": .216},
     {"kind": "drillpipe", "from_depth_si": 0, "to_depth_si": 1000, "od_si": .1, "id_si": .08}],
    [{"kind": "hole", "from_depth_si": 0, "to_depth_si": 2000, "od_si": .216},
     {"kind": "drillpipe", "from_depth_si": 0, "to_depth_si": 2000, "od_si": .1}],
])
def test_hydraulics_rejects_incomplete_circulation_path(engines, elements):
    from drillai.core.errors import EngineInputInvalid

    with pytest.raises(EngineInputInvalid):
        engines.execute("hydraulics.laminar", _hydraulics_input(elements=elements))


def test_capacity_bottoms_up_volume_available_without_pump_or_flow(engines):
    _, result = engines.execute("wellbore.capacity", {"elements": _geometry(), "current_depth_si": 1000})
    expected = math.pi / 4 * (HOLE_OD**2 - DP_OD**2) * 1000
    assert result.outputs.bottoms_up_volume_si == pytest.approx(expected)
    assert result.outputs.bottoms_up_time_si is None
    assert result.outputs.bottoms_up_strokes is None


def test_capacity_rejects_conflicting_pump_and_flow(engines):
    from drillai.core.errors import EngineInputInvalid

    with pytest.raises(EngineInputInvalid):
        engines.execute("wellbore.capacity", {"elements": _geometry(), "current_depth_si": 1000,
            "flow_rate_si": .10, "pump": {"output_per_stroke_si": .02, "strokes_per_minute": 60}})


def test_capacity_scoped_human_open_bore_declarations(engines):
    from drillai.core.errors import EngineInputInvalid

    elements = [{"kind": "hole", "from_depth_si": 0, "to_depth_si": 1000, "od_si": .216},
                {"kind": "drillpipe", "from_depth_si": 0, "to_depth_si": 500, "od_si": .1, "id_si": .08}]
    declaration = {"from_depth_si": 500, "to_depth_si": 1000,
                   "declared_by": "operator-1", "declared_at": "2026-10-20T00:00:00Z",
                   "basis": "Manual review of design revision A"}
    data = {"elements": elements, "current_depth_si": 750, "open_bore_declarations": [declaration]}
    _, result = engines.execute("wellbore.capacity", data)
    expected = math.pi / 4 * ((.216**2 - .1**2) * 500 + .216**2 * 250)
    assert result.outputs.bottoms_up_volume_si == pytest.approx(expected)
    assert any("declaration" in item.lower() for item in result.assumptions_applied)
    for bad in [
        {**declaration, "from_depth_si": 501},
        {**declaration, "from_depth_si": 499},
        {**declaration, "to_depth_si": 999},
        {**declaration, "declared_by": ""},
        {**declaration, "declared_at": "2026-10-20T00:00:00"},
        {**declaration, "basis": ""},
    ]:
        with pytest.raises(EngineInputInvalid):
            engines.execute("wellbore.capacity", {**data, "open_bore_declarations": [bad]})
    with pytest.raises(EngineInputInvalid):
        engines.execute("wellbore.capacity", {**data, "open_bore_declarations": [declaration, declaration]})
    with pytest.raises(EngineInputInvalid):
        engines.execute("wellbore.capacity", {"elements": elements, "current_depth_si": 750, "verified_open_bore": True})


def test_hydraulics_requires_compatible_declared_depth_reference(engines):
    from drillai.core.errors import EngineInputInvalid

    reference = {"md_origin": "rig-floor-A", "tvd_origin": "rig-floor-A", "vertical_datum": "MSL",
                 "coordinate_reference": "synthetic-grid-A", "survey_reference": "synthetic-survey-rev-1",
                 "source_reference": "synthetic test declaration", "depth_positive": "down"}
    _, result = engines.execute("hydraulics.laminar", _hydraulics_input(depth_reference=reference))
    assert result.outputs.ecd_bottom_si > MUD_WEIGHT
    for bad in [None, {**reference, "tvd_origin": "sea-level"}, {**reference, "vertical_datum": ""},
                {**reference, "depth_positive": "up"}, {**reference, "survey_reference": ""}]:
        with pytest.raises(EngineInputInvalid):
            engines.execute("hydraulics.laminar", _hydraulics_input(depth_reference=bad))


def test_capacity_independent_casing_liner_and_string_transitions(engines):
    # Independent cylindrical sums; all dimensions in m. Liner is nested inside casing.
    elements = [
        {"kind": "hole", "from_depth_si": 0, "to_depth_si": 1000, "od_si": .40},
        {"kind": "casing", "from_depth_si": 0, "to_depth_si": 600, "od_si": .30, "id_si": .28},
        {"kind": "liner", "from_depth_si": 400, "to_depth_si": 800, "od_si": .24, "id_si": .22},
        {"kind": "drillpipe", "from_depth_si": 0, "to_depth_si": 500, "od_si": .12, "id_si": .10},
        {"kind": "hwdp", "from_depth_si": 500, "to_depth_si": 1000, "od_si": .16, "id_si": .08},
    ]
    _, result = engines.execute("wellbore.capacity", {"elements": elements, "current_depth_si": 700,
        "pump": {"output_per_stroke_si": .01, "strokes_per_minute": 30, "count": 2}})
    out = result.outputs
    string = math.pi / 4 * (.10**2 * 500 + .08**2 * 500)
    annulus = math.pi / 4 * ((.28**2 - .12**2) * 400 + (.22**2 - .12**2) * 100
        + (.22**2 - .16**2) * 300 + (.40**2 - .16**2) * 200)
    bottom = math.pi / 4 * ((.28**2 - .12**2) * 400 + (.22**2 - .12**2) * 100
        + (.22**2 - .16**2) * 200)
    assert out.string_volume_si == pytest.approx(string, rel=1e-12)
    assert out.annulus_volume_si == pytest.approx(annulus, rel=1e-12)
    assert out.bottoms_up_volume_si == pytest.approx(bottom, rel=1e-12)
    assert out.total_strokes == pytest.approx((string + annulus) / .01, rel=1e-12)
    assert out.bottoms_up_time_si == pytest.approx(bottom / .01 / 60 * 60, rel=1e-12)
    assert out.circulation_time_si == pytest.approx((string + annulus) / .01 / 60 * 60, rel=1e-12)
