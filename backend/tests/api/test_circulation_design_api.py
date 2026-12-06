"""Synthetic, source-revisioned circulation API integration; not field validation."""

from __future__ import annotations

import copy

import pytest
from tests.api.conftest import headers
from tests.api.test_engineering_products_api import _create_well
from tests.engines.test_multi_annulus import component

pytestmark = pytest.mark.asyncio


async def test_scoped_physical_sample_assembly_survey_run_and_staleness(client, db):
    _, well, bore, _ = await _create_well(client, name="Synthetic circulation")
    auth = headers("engineer")
    arch_body = {
        "title": "synthetic physical",
        "wellbore_id": bore,
        "physical_inputs": {
            "geometry_complete_declared": True,
            "components": [
                component("h", "hole", "hole", 0, 100, 0.3),
                component("p", "pipe", "drillpipe", 0, 100, 0.1, 0.08),
            ],
        },
        "section_links": [],
    }
    arch = await client.post(f"/api/v1/wells/{well}/well-architectures", headers=auth, json=arch_body)
    assert arch.status_code == 201, arch.text
    a = arch.json()
    fluid_payload = {
        "sample_id": "test",
        "fluid_name": "synthetic",
        "sampled_at": "2026-01-01T00:00:00Z",
        "sampling_location": "bench",
        "density_si": 1000,
        "temperature_k": 293.15,
        "instrument": "synthetic",
        "calibration_basis": "synthetic declared SI",
        "newtonian_model_basis": "synthetic linear measurements",
        "source_reference": "synthetic",
        "source_revision": "1",
        "readings": [
            {"shear_rate_per_s": 10, "shear_stress_pa": 1},
            {"shear_rate_per_s": 1000, "shear_stress_pa": 100},
        ],
    }
    fluid = await client.post(
        f"/api/v1/wells/{well}/circulation-sources",
        headers=auth,
        json={"title": "fluid", "wellbore_id": bore, "kind": "fluid_sample", "fluid": fluid_payload},
    )
    assert fluid.status_code == 201, fluid.text
    f = fluid.json()
    assert f["version"]["payload"]["fit"]["viscosity_si"] == pytest.approx(0.1)
    equipment_payload = {
        "category": "drillpipe",
        "product_identifier": "declared-test-pipe",
        "od_si": 0.1,
        "id_si": 0.08,
        "source_reference": "synthetic statement",
        "source_revision": "1",
    }
    equipment_response = await client.post(
        f"/api/v1/wells/{well}/circulation-sources",
        headers=auth,
        json={
            "title": "Declared pipe",
            "wellbore_id": bore,
            "kind": "equipment_item",
            "equipment": equipment_payload,
        },
    )
    assert equipment_response.status_code == 201, equipment_response.text
    equipment = equipment_response.json()
    assert equipment["version"]["payload"]["equipment"]["provenance"] == "user_declared_unverified"
    assert (
        await client.post(
            f"/api/v1/wells/{well}/circulation-sources",
            headers=auth,
            json={
                "title": "Bad claim",
                "wellbore_id": bore,
                "kind": "equipment_item",
                "equipment": {**equipment_payload, "provenance": "manufacturer_verified"},
            },
        )
    ).status_code == 422
    assembly_payload = {
        "architecture_id": a["artifact"]["id"],
        "architecture_revision_id": a["version"]["id"],
        "pipe_string_id": "pipe",
        "ordered_component_ids": ["p"],
        "return_annulus_id": "pipe::hole",
        "continuity_basis": "synthetic explicit",
        "uniform_bores_basis": "synthetic straight bore",
        "concentric_basis": "synthetic centered",
        "equipment_links": [
            {
                "component_id": "p",
                "artifact_id": equipment["artifact"]["id"],
                "revision_id": equipment["version"]["id"],
            }
        ],
    }
    mismatched = await client.post(
        f"/api/v1/wells/{well}/circulation-sources",
        headers=auth,
        json={
            "title": "wrong component",
            "wellbore_id": bore,
            "kind": "tubular_assembly",
            "assembly": {**assembly_payload, "ordered_component_ids": ["h"]},
        },
    )
    assert mismatched.status_code == 422
    wrong_item = await client.post(
        f"/api/v1/wells/{well}/circulation-sources",
        headers=auth,
        json={
            "title": "wrong size",
            "wellbore_id": bore,
            "kind": "equipment_item",
            "equipment": {**equipment_payload, "od_si": 0.11},
        },
    )
    assert wrong_item.status_code == 201
    wrong_link = {
        **assembly_payload["equipment_links"][0],
        "artifact_id": wrong_item.json()["artifact"]["id"],
        "revision_id": wrong_item.json()["version"]["id"],
    }
    assert (
        await client.post(
            f"/api/v1/wells/{well}/circulation-sources",
            headers=auth,
            json={
                "title": "wrong diameter",
                "wellbore_id": bore,
                "kind": "tubular_assembly",
                "assembly": {**assembly_payload, "equipment_links": [wrong_link]},
            },
        )
    ).status_code == 422
    _, other_well, other_bore, _ = await _create_well(client, name="Other circulation")
    foreign_item = await client.post(
        f"/api/v1/wells/{other_well}/circulation-sources",
        headers=auth,
        json={
            "title": "other well item",
            "wellbore_id": other_bore,
            "kind": "equipment_item",
            "equipment": equipment_payload,
        },
    )
    assert foreign_item.status_code == 201
    foreign_link = {
        **assembly_payload["equipment_links"][0],
        "artifact_id": foreign_item.json()["artifact"]["id"],
        "revision_id": foreign_item.json()["version"]["id"],
    }
    assert (
        await client.post(
            f"/api/v1/wells/{well}/circulation-sources",
            headers=auth,
            json={
                "title": "foreign item",
                "wellbore_id": bore,
                "kind": "tubular_assembly",
                "assembly": {**assembly_payload, "equipment_links": [foreign_link]},
            },
        )
    ).status_code == 409
    assembly = await client.post(
        f"/api/v1/wells/{well}/circulation-sources",
        headers=auth,
        json={
            "title": "assembly",
            "wellbore_id": bore,
            "kind": "tubular_assembly",
            "assembly": assembly_payload,
        },
    )
    assert assembly.status_code == 201, assembly.text
    ass = assembly.json()
    survey = await client.post(
        f"/api/v1/wells/{well}/surveys",
        headers=auth,
        json={
            "wellbore_id": bore,
            "name": "synthetic plan",
            "kind": "plan",
            "expected_current_version": 0,
            "reason": "synthetic",
            "datum": "rkb",
            "stations": [
                {
                    "md_value": md,
                    "md_unit": "m",
                    "inclination_value": 0,
                    "azimuth_value": 0,
                    "azimuth_reference": "true",
                    "azimuth_reference_id": "synthetic",
                    "source": "plan",
                }
                for md in (0, 100)
            ],
        },
    )
    assert survey.status_code == 201, survey.text
    payload = {
        "title": "screening",
        "wellbore_id": bore,
        "assembly_id": ass["artifact"]["id"],
        "assembly_revision_id": ass["version"]["id"],
        "fluid_id": f["artifact"]["id"],
        "fluid_revision_id": f["version"]["id"],
        "trajectory_id": survey.json()["trajectory"]["id"],
        "bit_md_si": 100,
        "flow_rate_si": 0.0001,
        "total_flow_area_si": 0.0004,
        "discharge_coefficient": 0.95,
        "surface_loss_si": 0,
        "input_basis": "Synthetic explicitly declared inputs",
    }
    key = headers("engineer", **{"Idempotency-Key": "circulation-scenario-test"})
    result = await client.post(f"/api/v1/wells/{well}/circulation-scenarios", headers=key, json=payload)
    assert result.status_code == 201, result.text
    run = result.json()["calculation"]
    assert run["engine_key"] == "hydraulics.concentric_circulation"
    assert run["result"]["bit_ecd_si"] > 1000
    assert (
        await client.post(f"/api/v1/wells/{well}/circulation-scenarios", headers=key, json=payload)
    ).json() == result.json()
    listing = await client.get(
        f"/api/v1/wells/{well}/circulation-sources", params={"wellbore_id": bore}, headers=auth
    )
    item = next(x for x in listing.json()["items"] if x["artifact"]["kind"] == "circulation_scenario")
    assert item["changed_sources"] == [] and item["runs"][0]["id"] == run["engine_run_id"]
    equipment_revision = await client.post(
        f"/api/v1/circulation-sources/{equipment['artifact']['id']}/revisions",
        headers=auth,
        json={
            "expected_current_version": 1,
            "change_reason": "correct declared source",
            "equipment": {**equipment_payload, "source_revision": "2"},
        },
    )
    assert equipment_revision.status_code == 201, equipment_revision.text
    listing = await client.get(
        f"/api/v1/wells/{well}/circulation-sources", params={"wellbore_id": bore}, headers=auth
    )
    item = next(x for x in listing.json()["items"] if x["artifact"]["kind"] == "circulation_scenario")
    assert item["changed_sources"] == ["equipment:p"] and item["runs"][0]["id"] == run["engine_run_id"]
    assert (
        await client.post(f"/api/v1/wells/{well}/circulation-scenarios", headers=auth, json=payload)
    ).status_code == 409
    equipment_history = await client.get(
        f"/api/v1/circulation-sources/{equipment['artifact']['id']}/revisions", headers=auth
    )
    assert equipment_history.json()["items"][1]["version"]["payload"]["equipment"]["source_revision"] == "1"
    new_fluid = copy.deepcopy(fluid_payload)
    new_fluid["density_si"] = 1100
    revision = await client.post(
        f"/api/v1/circulation-sources/{f['artifact']['id']}/revisions",
        headers=auth,
        json={"expected_current_version": 1, "change_reason": "new synthetic sample", "fluid": new_fluid},
    )
    assert revision.status_code == 201, revision.text
    listing = await client.get(
        f"/api/v1/wells/{well}/circulation-sources", params={"wellbore_id": bore}, headers=auth
    )
    item = next(x for x in listing.json()["items"] if x["artifact"]["kind"] == "circulation_scenario")
    assert (
        item["changed_sources"] == ["fluid", "equipment:p"] and item["runs"][0]["id"] == run["engine_run_id"]
    )
    assert (
        await client.post(f"/api/v1/wells/{well}/circulation-scenarios", headers=auth, json=payload)
    ).status_code == 409
    denied = await client.post(
        f"/api/v1/wells/{well}/circulation-sources",
        headers=headers("viewer"),
        json={"title": "unauthorized", "wellbore_id": bore, "kind": "fluid_sample", "fluid": fluid_payload},
    )
    assert denied.status_code == 403
    history = await client.get(f"/api/v1/circulation-sources/{f['artifact']['id']}/revisions", headers=auth)
    assert [v["version"]["version"] for v in history.json()["items"]] == [2, 1]
    assert history.json()["items"][1]["version"]["payload"]["fluid"]["density_si"] == 1000
    from sqlalchemy import update

    from drillai.db.models import EngineRun

    async with db.session() as session:
        await session.execute(
            update(EngineRun).where(EngineRun.id == run["engine_run_id"]).values(outputs={"tampered": True})
        )
    listing = await client.get(
        f"/api/v1/wells/{well}/circulation-sources", params={"wellbore_id": bore}, headers=auth
    )
    item = next(x for x in listing.json()["items"] if x["artifact"]["kind"] == "circulation_scenario")
    assert "calculation_integrity" in item["changed_sources"] and item["runs"] == []
    _, other_well, other_bore, _ = await _create_well(client, name="Foreign circulation")
    cross = {**payload, "wellbore_id": other_bore, "fluid_revision_id": revision.json()["version"]["id"]}
    assert (
        await client.post(f"/api/v1/wells/{other_well}/circulation-scenarios", headers=auth, json=cross)
    ).status_code == 409


@pytest.mark.postgres
async def test_postgres_competing_fluid_revisions_have_one_winner(postgres_url, tmp_path):
    """Two independent HTTP transactions contend on one exact source revision."""
    import asyncio

    import httpx
    import pgserver

    from drillai.api.app import _warm_registries, create_app
    from drillai.core.config import Settings

    # Keep the session-scoped PostgreSQL fixture untouched for subsequent migration tests.
    data_dir = tmp_path / "circulation-postgres"
    data_dir.mkdir()
    server = pgserver.get_server(str(data_dir))
    isolated_url = server.get_uri().replace("postgresql://", "postgresql+asyncpg://")
    app = create_app(
        Settings(
            _env_file=None,
            environment="test",
            auth_enabled=False,
            database_url=isolated_url,
            blob_backend="memory",
            scheduler_enabled=False,
        )
    )
    app.state.catalogues = _warm_registries()
    await app.state.database.create_all()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
            _, well, bore, _ = await _create_well(http, name="PG competing sample revisions")
            auth = headers("engineer")
            sample = {
                "sample_id": "bench",
                "fluid_name": "synthetic",
                "sampled_at": "2026-01-01T00:00:00Z",
                "sampling_location": "bench",
                "density_si": 1000,
                "temperature_k": 293.15,
                "instrument": "synthetic",
                "calibration_basis": "synthetic",
                "newtonian_model_basis": "synthetic linear measurements",
                "source_reference": "test",
                "source_revision": "1",
                "readings": [
                    {"shear_rate_per_s": 10, "shear_stress_pa": 1},
                    {"shear_rate_per_s": 1000, "shear_stress_pa": 100},
                ],
            }
            created = await http.post(
                f"/api/v1/wells/{well}/circulation-sources",
                headers=auth,
                json={"title": "sample", "wellbore_id": bore, "kind": "fluid_sample", "fluid": sample},
            )
            assert created.status_code == 201, created.text
            aid = created.json()["artifact"]["id"]
            path = f"/api/v1/circulation-sources/{aid}/revisions"
            one, two = await asyncio.gather(
                *[
                    http.post(
                        path,
                        headers=auth,
                        json={
                            "expected_current_version": 1,
                            "change_reason": f"competing revision {density}",
                            "fluid": {**sample, "density_si": density},
                        },
                    )
                    for density in (1050, 1100)
                ]
            )
            assert sorted([one.status_code, two.status_code]) == [201, 409], (one.text, two.text)
            history = await http.get(path, headers=auth)
            assert history.status_code == 200 and [
                x["version"]["version"] for x in history.json()["items"]
            ] == [2, 1]
            assert history.json()["items"][1]["version"]["payload"]["fluid"]["density_si"] == 1000
            # Repeat the same scoped source/scenario/staleness/integrity HTTP journey on PostgreSQL.
            await test_scoped_physical_sample_assembly_survey_run_and_staleness(http, app.state.database)
    finally:
        await app.state.database.dispose()
        server.cleanup()
