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
    assert next(x for x in listing.json()["items"] if x["artifact"]["kind"] == "tubular_assembly")[
        "changed_sources"
    ] == ["equipment:p"]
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


async def test_bha_planned_instances_revision_scope_and_dependency_changes(client, db):
    _, well, bore, _ = await _create_well(client, name="BHA well")
    _, foreign_well, foreign_bore, _ = await _create_well(client, name="Other BHA well")
    auth = headers("engineer")
    product_body = {
        "category": "mud_motor",
        "product_identifier": "declared motor",
        "od_si": 0.12,
        "id_si": 0.05,
        "source_reference": "declared envelope only",
        "source_revision": "A",
    }

    async def create_product(w, b):
        r = await client.post(
            f"/api/v1/wells/{w}/circulation-sources",
            headers=auth,
            json={"title": "Envelope", "wellbore_id": b, "kind": "equipment_item", "equipment": product_body},
        )
        assert r.status_code == 201, r.text
        return r.json()

    product = await create_product(well, bore)
    foreign = await create_product(foreign_well, foreign_bore)

    def ref(o):
        return {"artifact_id": o["artifact"]["id"], "revision_id": o["version"]["id"]}

    instance = {
        "component_id": "motor-A",
        "product": ref(product),
        "state": "planned",
        "top_md_si": 10,
        "bottom_md_si": 20,
        "installed_length_si": 10,
        "placement_basis": "declared planning basis",
        "top_connection": "declared X",
        "bottom_connection": "declared Y",
    }

    async def create_instance(value, key=None):
        return await client.post(
            f"/api/v1/wells/{well}/circulation-sources",
            headers={**auth, **({"Idempotency-Key": key} if key else {})},
            json={
                "title": "planned motor",
                "wellbore_id": bore,
                "kind": "equipment_instance",
                "instance": value,
            },
        )

    assert (await create_instance({**instance, "product": ref(foreign)})).status_code == 409
    assert (await create_instance({**instance, "installed_length_si": 9})).status_code == 422
    first = await create_instance(instance, "bha-instance-unique")
    assert first.status_code == 201, first.text
    a = first.json()
    assert (await create_instance(instance, "bha-instance-unique")).json()["artifact"]["id"] == a["artifact"][
        "id"
    ]
    second = await create_instance(
        {**instance, "component_id": "motor-B", "top_md_si": 20, "bottom_md_si": 30}
    )
    assert second.status_code == 201, second.text
    b = second.json()
    bha = {"configuration": "planned", "basis": "synthetic", "components": [ref(a), ref(b)]}

    async def save_bha(value):
        return await client.post(
            f"/api/v1/wells/{well}/circulation-sources",
            headers=auth,
            json={"title": "Plan", "wellbore_id": bore, "kind": "bha_assembly", "bha": value},
        )

    assert (await save_bha({**bha, "components": [ref(b), ref(a)]})).status_code == 422
    assert (await save_bha({**bha, "components": [ref(a), ref(a)]})).status_code == 422
    assert (await save_bha({**bha, "configuration": "installed"})).status_code == 422
    result = await save_bha(bha)
    assert result.status_code == 201, result.text
    saved = result.json()
    assert [x["instance"]["component_id"] for x in saved["version"]["payload"]["component_snapshots"]] == [
        "motor-A",
        "motor-B",
    ]
    assert "not verified" in saved["version"]["payload"]["warnings"][0]

    def revision_body(value):
        return {"expected_current_version": 1, "change_reason": "correct plan", "instance": value}

    rev_url = f"/api/v1/circulation-sources/{a['artifact']['id']}/revisions"
    assert (
        await client.post(
            rev_url, headers=auth, json=revision_body({**instance, "component_id": "new-identity"})
        )
    ).status_code == 422
    assert (
        await client.post(rev_url, headers=auth, json=revision_body({**instance, "state": "installed"}))
    ).status_code == 422
    changed = await client.post(
        rev_url, headers=auth, json=revision_body({**instance, "serial_number": "declared-serial"})
    )
    assert changed.status_code == 201, changed.text
    assert (await client.post(rev_url, headers=auth, json=revision_body(instance))).status_code == 409
    listing = (
        await client.get(
            f"/api/v1/wells/{well}/circulation-sources", params={"wellbore_id": bore}, headers=auth
        )
    ).json()["items"]
    assert next(x for x in listing if x["artifact"]["id"] == saved["artifact"]["id"])["changed_sources"] == [
        "component:motor-A"
    ]
    assert (await save_bha(bha)).status_code == 409
    history = await client.get(f"/api/v1/circulation-sources/{a['artifact']['id']}/revisions", headers=auth)
    assert history.json()["items"][1]["version"]["payload"]["instance"]["serial_number"] is None
    product_revision = await client.post(
        f"/api/v1/circulation-sources/{product['artifact']['id']}/revisions",
        headers=auth,
        json={
            "expected_current_version": 1,
            "change_reason": "declared source updated",
            "equipment": {**product_body, "source_revision": "B"},
        },
    )
    assert product_revision.status_code == 201
    listing = (
        await client.get(
            f"/api/v1/wells/{well}/circulation-sources", params={"wellbore_id": bore}, headers=auth
        )
    ).json()["items"]
    assert next(x for x in listing if x["artifact"]["id"] == b["artifact"]["id"])["changed_sources"] == [
        "product"
    ]
    assert next(x for x in listing if x["artifact"]["id"] == saved["artifact"]["id"])["changed_sources"] == [
        "component:motor-A",
        "product:motor-B",
    ]


async def test_explicit_topology_binds_bha_physical_geometry_and_rejects_stale_sources(client, db):
    _, well, bore, section = await _create_well(client, name="Topology well")
    auth = headers("engineer")
    update = await client.patch(f"/api/v1/wellbores/{bore}/sections/{section}", headers=headers("well_manager"), json={"planned_top_md_si": 0, "planned_bottom_md_si": 30, "hole_diameter_si": 0.3})
    assert update.status_code == 200, update.text

    def ref(x):
        return {"artifact_id": x["artifact"]["id"], "revision_id": x["version"]["id"]}

    async def source(kind, title, value):
        key = {
            "equipment_item": "equipment",
            "equipment_instance": "instance",
            "bha_assembly": "bha",
            "flow_topology": "topology",
        }[kind]
        return await client.post(
            f"/api/v1/wells/{well}/circulation-sources",
            headers=auth,
            json={"title": title, "wellbore_id": bore, "kind": kind, key: value},
        )

    pipe_spec = {
        "category": "drillpipe",
        "product_identifier": "pipe",
        "od_si": 0.1,
        "id_si": 0.08,
        "source_reference": "declared",
        "source_revision": "1",
    }
    bit_spec = {**pipe_spec, "category": "bit", "product_identifier": "bit"}
    profile = [
        {"segment_id": "body", "side": "internal", "start_si": 0, "end_si": 18,
         "diameter_si": 0.08, "basis": "synthetic declaration", "source_locator": "drawing section 1"},
        {"segment_id": "joint", "side": "internal", "start_si": 18, "end_si": 20,
         "diameter_si": 0.07, "basis": "synthetic declaration", "source_locator": "drawing section 2"},
        {"segment_id": "outside", "side": "external", "start_si": 0, "end_si": 20,
         "diameter_si": 0.1, "basis": "synthetic declaration", "source_locator": "drawing section 3"},
    ]
    malformed = copy.deepcopy(profile)
    malformed[1]["start_si"] = 17
    assert (await source("equipment_item", "overlapping profile", {**pipe_spec, "declared_profile": malformed})).status_code == 422
    pipe_response = await source("equipment_item", "pipe", {**pipe_spec, "nominal_length_si": 20, "declared_profile": profile})
    assert pipe_response.status_code == 201, pipe_response.text
    pipe_product = pipe_response.json()
    assert pipe_product["version"]["payload"]["equipment"]["declared_profile"] == profile
    bit_product = (await source("equipment_item", "bit", bit_spec)).json()
    pipe_data = {
        "component_id": "p",
        "product": ref(pipe_product),
        "state": "planned",
        "top_md_si": 0,
        "bottom_md_si": 20,
        "installed_length_si": 20,
        "placement_basis": "declared",
    }
    bit_data = {
        **pipe_data,
        "component_id": "bit",
        "product": ref(bit_product),
        "top_md_si": 20,
        "bottom_md_si": 30,
        "installed_length_si": 10,
    }
    pipe = (await source("equipment_instance", "pipe instance", pipe_data)).json()
    bit = (await source("equipment_instance", "bit instance", bit_data)).json()
    bha_response = await source(
        "bha_assembly",
        "BHA",
        {"configuration": "planned", "basis": "declared", "components": [ref(pipe), ref(bit)]},
    )
    assert bha_response.status_code == 201, bha_response.text
    bha = bha_response.json()
    physical = {
        "geometry_complete_declared": True,
        "components": [
            component("h", "hole", "hole", 0, 30, 0.3),
            component("p", "pipe", "drillpipe", 0, 20, 0.1, 0.08),
            component("bit", "pipe", "bha", 20, 30, 0.1, 0.08),
        ],
    }
    arch_response = await client.post(
        f"/api/v1/wells/{well}/well-architectures",
        headers=auth,
        json={"title": "Physical", "wellbore_id": bore, "physical_inputs": physical, "section_links": [{"element_index": 0, "section_id": section, "kind": "hole"}]},
    )
    assert arch_response.status_code == 201, arch_response.text
    arch = arch_response.json()

    def node(node_id, kind, md):
        return {"node_id": node_id, "kind": kind, "md_si": md, "basis": "declared"}

    def edge(eid, start, end, kind, geometry, area=None):
        return {
            "edge_id": eid,
            "from_node": start,
            "to_node": end,
            "kind": kind,
            "geometry_id": geometry,
            "basis": "declared",
            "area_si": area,
        }

    topology = {
        "architecture": ref(arch),
        "bha": ref(bha),
        "basis": "synthetic declarations",
        "nodes": [
            node("pump", "pump_discharge", 0),
            node("p20", "junction", 20),
            node("bit", "bit_plenum", 30),
            node("exit", "tool_port", 30),
            node("a20", "junction", 20),
            node("return", "return", 0),
        ],
        "edges": [
            edge("e1", "pump", "p20", "internal", "p"),
            edge("e2", "p20", "bit", "tool_passage", "bit", 0.0005),
            edge("e3", "bit", "exit", "nozzle", "bit", 0.0003),
            edge("e4", "exit", "a20", "annulus", "pipe::hole"),
            edge("e5", "a20", "return", "annulus", "pipe::hole"),
        ],
    }
    created = await source("flow_topology", "Declared graph", topology)
    assert created.status_code == 201, created.text
    graph = created.json()
    assert graph["version"]["payload"]["architecture_hash"] == arch["version"]["content_hash"]
    assert graph["version"]["payload"]["bha_hash"] == bha["version"]["content_hash"]
    assert "No pressure calculation" in graph["version"]["payload"]["warnings"][-1]
    wrong = copy.deepcopy(topology)
    wrong["edges"][3]["geometry_id"] = "axis::hole"
    assert (await source("flow_topology", "wrong annulus", wrong)).status_code == 422
    wrong = copy.deepcopy(topology)
    wrong["edges"][2]["area_si"] = None
    assert (await source("flow_topology", "no area", wrong)).status_code == 422
    wrong = copy.deepcopy(topology)
    wrong["edges"][0]["geometry_id"] = "bit"
    assert (await source("flow_topology", "wrong component", wrong)).status_code == 422
    wrong = copy.deepcopy(topology)
    wrong["edges"].append(edge("cycle", "a20", "bit", "declared_connection", "user-port", 0.001))
    assert (await source("flow_topology", "cycle", wrong)).status_code == 422
    # Real governed draft binding: exact topology, CAS and transitive product invalidation.
    run = await client.post(f"/api/v1/well-architectures/{arch['artifact']['id']}/revisions/{arch['version']['id']}/calculate", headers=auth)
    assert run.status_code == 201, run.text
    program = await client.post(f"/api/v1/wells/{well}/engineering-products/generate-well-design-draft", headers=auth,
        json={"title": "Declared topology program", "wellbore_id": bore, "architecture_id": arch["artifact"]["id"], "architecture_run_id": run.json()["engine_run_id"]})
    assert program.status_code == 201, program.text
    item = program.json()
    pid = item["artifact"]["id"]
    def editable(value):
        if isinstance(value, list):
            return [editable(v) for v in value]
        if isinstance(value, dict):
            return {k: editable(v) for k, v in value.items() if k not in {"value_si", "canonical_unit", "entered_by", "entered_at"}}
        return value
    body = editable(item["version"]["payload"])
    body["topology_snapshot"] = {"artifact_id": graph["artifact"]["id"], "revision_id": graph["version"]["id"], "content_hash": graph["version"]["content_hash"]}
    wrong_body = copy.deepcopy(body)
    wrong_body["topology_snapshot"]["content_hash"] = "0" * 64
    endpoint = f"/api/v1/engineering-products/{pid}/versions"
    attempt = {"expected_current_version": 1, "change_reason": "Bind declared topology", "payload": wrong_body}
    assert (await client.post(endpoint, headers=auth, json=attempt)).status_code == 409
    attempt["payload"] = body
    bound = await client.post(endpoint, headers=auth, json=attempt)
    assert bound.status_code == 201, bound.text
    pv = bound.json()["version"]["id"]
    assert (await client.post(endpoint, headers=auth, json=attempt)).status_code == 409
    removed = copy.deepcopy(body)
    removed["topology_snapshot"] = None
    assert (await client.post(endpoint, headers=auth, json={"expected_current_version": 2, "change_reason": "remove", "payload": removed})).status_code == 422
    validation = await client.post(f"/api/v1/engineering-products/{pid}/versions/{pv}/validate", headers=auth)
    assert validation.status_code == 200, validation.text
    assert not any(f["code"] == "topology_snapshot_stale" for f in validation.json()["validation"]["findings"])
    # New architecture and matching topology must be rebound together; failure
    # must not persist a mixed Program revision or alter its historical snapshot.
    arch_revision = await client.post(
        f"/api/v1/well-architectures/{arch['artifact']['id']}/revisions", headers=auth,
        json={"expected_current_version": 1, "change_reason": "New declared geometry revision",
              "physical_inputs": physical,
              "section_links": [{"element_index": 0, "section_id": section, "kind": "hole"}]},
    )
    assert arch_revision.status_code == 201, arch_revision.text
    new_arch = arch_revision.json()
    new_run = await client.post(
        f"/api/v1/well-architectures/{arch['artifact']['id']}/revisions/{new_arch['version']['id']}/calculate",
        headers=auth,
    )
    assert new_run.status_code == 201, new_run.text
    next_topology = copy.deepcopy(topology)
    next_topology["architecture"] = ref(new_arch)
    next_graph_response = await source("flow_topology", "Refreshed graph", next_topology)
    assert next_graph_response.status_code == 201, next_graph_response.text
    next_graph = next_graph_response.json()
    rebind_body = editable(bound.json()["version"]["payload"])
    rebind = {"expected_current_version": 2, "change_reason": "Rebind both exact sources",
              "payload": rebind_body, "refresh_well_design": True,
              "architecture_id": arch["artifact"]["id"], "architecture_run_id": new_run.json()["engine_run_id"]}
    assert (await client.post(endpoint, headers=auth, json=rebind)).status_code == 409
    rebind_body["topology_snapshot"] = {"artifact_id": next_graph["artifact"]["id"],
        "revision_id": next_graph["version"]["id"], "content_hash": next_graph["version"]["content_hash"]}
    rebound = await client.post(endpoint, headers=auth, json=rebind)
    assert rebound.status_code == 201, rebound.text
    assert rebound.json()["version"]["payload"]["architecture_snapshot"]["version_id"] == new_arch["version"]["id"]
    assert rebound.json()["version"]["payload"]["topology_snapshot"]["revision_id"] == next_graph["version"]["id"]
    assert (await client.post(endpoint, headers=auth, json=rebind)).status_code == 409
    historical = await client.get(f"/api/v1/engineering-products/{pid}/versions/{pv}", headers=auth)
    assert historical.json()["version"]["payload"]["topology_snapshot"]["revision_id"] == graph["version"]["id"]
    pv = rebound.json()["version"]["id"]
    revision = await client.post(
        f"/api/v1/circulation-sources/{bit_product['artifact']['id']}/revisions",
        headers=auth,
        json={
            "expected_current_version": 1,
            "change_reason": "source change",
            "equipment": {**bit_spec, "source_revision": "2"},
        },
    )
    assert revision.status_code == 201
    detail = await client.get(f"/api/v1/engineering-products/{pid}/versions/{pv}", headers=auth)
    assert detail.status_code == 200 and detail.json()["topology_current"] is False
    assert "bha/product:bit" in detail.json()["topology_changes"]
    validation = await client.post(f"/api/v1/engineering-products/{pid}/versions/{pv}/validate", headers=auth)
    assert validation.status_code == 200, validation.text
    assert any(f["code"] == "topology_snapshot_stale" for f in validation.json()["validation"]["findings"])
    blocked_export = await client.get(f"/api/v1/engineering-products/{pid}/versions/{pv}/exports/json", headers=auth)
    assert blocked_export.status_code == 409, blocked_export.text
    old = await client.get(f"/api/v1/engineering-products/{pid}/versions/{item['version']['id']}", headers=auth)
    assert old.status_code == 200 and not old.json()["version"]["payload"].get("topology_snapshot")
    listing = (
        await client.get(
            f"/api/v1/wells/{well}/circulation-sources", params={"wellbore_id": bore}, headers=auth
        )
    ).json()["items"]
    assert next(x for x in listing if x["artifact"]["id"] == graph["artifact"]["id"])["changed_sources"] == [
        "architecture", "bha/product:bit"
    ]
    assert next(x for x in listing if x["artifact"]["id"] == next_graph["artifact"]["id"])["changed_sources"] == [
        "bha/product:bit"
    ]
    assert (await source("flow_topology", "stale", topology)).status_code == 409
    history = await client.get(
        f"/api/v1/circulation-sources/{graph['artifact']['id']}/revisions", headers=auth
    )
    assert (
        history.status_code == 200 and history.json()["items"][0]["version"]["id"] == graph["version"]["id"]
    )
