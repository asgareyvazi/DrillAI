"""Integration of draft architecture revisions with master data and persisted runs."""
import pytest
from tests.api.conftest import headers
from tests.api.test_engineering_products_api import _create_well

pytestmark = pytest.mark.asyncio


async def test_revision_source_freshness_and_calculation(client):
    _, well, bore, section_id = await _create_well(client)
    auth = headers("well_manager")
    update = await client.patch(f"/api/v1/wellbores/{bore}/sections/{section_id}", headers=auth, json={"planned_top_md_si": 0, "planned_bottom_md_si": 1000, "hole_diameter_si": 0.216})
    assert update.status_code == 200, update.text
    payload = {"title": "Synthetic architecture", "wellbore_id": bore,
        "capacity_inputs": {"elements": [
            {"kind": "hole", "from_depth_si": 0, "to_depth_si": 1000, "od_si": 0.216},
            {"kind": "drillpipe", "from_depth_si": 0, "to_depth_si": 1000, "od_si": 0.127, "id_si": 0.1}],
            "current_depth_si": 1000},
        "section_links": [{"element_index": 0, "section_id": section_id, "kind": "hole"}]}
    keyed_auth = {**auth, "Idempotency-Key": "architecture-create-test"}
    created = await client.post(f"/api/v1/wells/{well}/well-architectures", json=payload, headers=keyed_auth)
    assert created.status_code == 201, created.text
    replay = await client.post(f"/api/v1/wells/{well}/well-architectures", json=payload, headers=keyed_auth)
    assert replay.status_code == 201 and replay.json()["version"]["id"] == created.json()["version"]["id"]
    conflict = await client.post(f"/api/v1/wells/{well}/well-architectures", json={**payload, "title": "Different"}, headers=keyed_auth)
    assert conflict.status_code == 409
    data = created.json()
    art, rev = data["artifact"]["id"], data["version"]["id"]
    assert data["changed_sources"] == []
    result = await client.post(f"/api/v1/well-architectures/{art}/revisions/{rev}/calculate", headers=auth)
    assert result.status_code == 201, result.text
    read = await client.get(f"/api/v1/wells/{well}/well-architectures", params={"wellbore_id": bore}, headers=auth)
    assert read.status_code == 200, read.text
    assert read.json()["items"][0]["runs"][0]["input_source_id"] == rev
    update = await client.patch(f"/api/v1/wellbores/{bore}/sections/{section_id}", headers=auth, json={"hole_diameter_si": 0.25})
    assert update.status_code == 200, update.text
    stale = await client.get(f"/api/v1/well-architectures/{art}/revisions/{rev}", headers=auth)
    assert stale.json()["changed_sources"]
    blocked = await client.post(f"/api/v1/well-architectures/{art}/revisions/{rev}/calculate", headers=auth)
    assert blocked.status_code == 409, blocked.text
    revised_inputs = payload["capacity_inputs"]
    revised_inputs["elements"][0]["od_si"] = 0.25
    revised = await client.post(f"/api/v1/well-architectures/{art}/revisions", headers=auth, json={
        "capacity_inputs": revised_inputs, "section_links": payload["section_links"],
        "expected_current_version": 1, "change_reason": "Refresh changed master hole diameter"})
    assert revised.status_code == 201, revised.text
    assert revised.json()["version"]["supersedes_version_id"] == rev
    old = await client.post(f"/api/v1/well-architectures/{art}/revisions/{rev}/calculate", headers=auth)
    assert old.status_code == 409
    duplicate = await client.post(f"/api/v1/well-architectures/{art}/revisions", headers=auth, json={
        "capacity_inputs": revised_inputs, "section_links": payload["section_links"],
        "expected_current_version": 1, "change_reason": "Competing edit"})
    assert duplicate.status_code == 409


async def test_foreign_section_rejected(client):
    _, well, bore, _ = await _create_well(client, name="First")
    _, _, _, other_section = await _create_well(client, name="Second")
    response = await client.post(f"/api/v1/wells/{well}/well-architectures", headers=headers("well_manager"), json={
        "title": "invalid", "wellbore_id": bore, "capacity_inputs": {"elements": [
            {"kind": "hole", "from_depth_si": 0, "to_depth_si": 1000, "od_si": 0.216},
            {"kind": "drillpipe", "from_depth_si": 0, "to_depth_si": 1000, "od_si": 0.127, "id_si": 0.1}]},
        "section_links": [{"element_index": 0, "section_id": other_section, "kind": "hole"}]})
    assert response.status_code == 422, response.text


async def test_cross_tenant_and_role_isolation(fabric):
    alpha = fabric.alpha
    body = {"title": "Synthetic", "wellbore_id": alpha.wellbore_id, "capacity_inputs": {"elements": [
        {"kind": "hole", "from_depth_si": 0, "to_depth_si": 1000, "od_si": 0.216},
        {"kind": "drillpipe", "from_depth_si": 0, "to_depth_si": 1000, "od_si": 0.127, "id_si": 0.1}]},
        "section_links": []}
    url = f"/api/v1/wells/{alpha.well_id}/well-architectures"
    created = await fabric.http.post(url, json=body, headers=alpha.headers)
    assert created.status_code == 201, created.text
    art, rev = created.json()["artifact"]["id"], created.json()["version"]["id"]
    foreign = await fabric.http.get(f"/api/v1/well-architectures/{art}/revisions/{rev}", headers=fabric.bravo.headers)
    assert foreign.status_code == 404, foreign.text
    foreign_run = await fabric.http.post(f"/api/v1/well-architectures/{art}/revisions/{rev}/calculate", headers=fabric.bravo.headers)
    assert foreign_run.status_code == 404, foreign_run.text
    foreign_list = await fabric.http.get(url, params={"wellbore_id": alpha.wellbore_id}, headers=fabric.bravo.headers)
    assert foreign_list.status_code == 404, foreign_list.text


async def test_relevant_source_revision_detects_change_and_revert_but_not_metadata(client):
    _, well, bore, section = await _create_well(client)
    auth = headers("well_manager")
    section_path = f"/api/v1/wellbores/{bore}/sections/{section}"
    assert (await client.patch(section_path, headers=auth, json={"planned_top_md_si": 0, "planned_bottom_md_si": 1000, "hole_diameter_si": 0.216})).status_code == 200
    body = {"title": "Source history", "wellbore_id": bore, "capacity_inputs": {"elements": [
        {"kind": "hole", "from_depth_si": 0, "to_depth_si": 1000, "od_si": 0.216},
        {"kind": "drillpipe", "from_depth_si": 0, "to_depth_si": 1000, "od_si": 0.127, "id_si": 0.1}]},
        "section_links": [{"element_index": 0, "section_id": section, "kind": "hole"}]}
    created = await client.post(f"/api/v1/wells/{well}/well-architectures", headers=auth, json=body)
    assert created.status_code == 201, created.text
    item = created.json()
    art, rev = item["artifact"]["id"], item["version"]["id"]
    source = item["version"]["payload"]["section_links"][0]
    assert source["source_scope"]["wellbore_id"] == bore
    assert source["source_kind"] == "planned_master_section" and len(source["source_hash"]) == 64
    assert (await client.patch(section_path, headers=auth, json={"name": "Renamed only"})).status_code == 200
    read_path = f"/api/v1/well-architectures/{art}/revisions/{rev}"
    assert (await client.get(read_path, headers=auth)).json()["changed_sources"] == []
    assert (await client.patch(section_path, headers=auth, json={"hole_diameter_si": 0.23})).status_code == 200
    changed = (await client.get(read_path, headers=auth)).json()["changed_sources"][0]
    assert changed["reason"] == "source_fields_changed"
    assert changed["fields"] == [{"field": "od_si", "before": 0.216, "after": 0.23}]
    assert (await client.patch(section_path, headers=auth, json={"hole_diameter_si": 0.216})).status_code == 200
    changed = (await client.get(read_path, headers=auth)).json()["changed_sources"][0]
    assert changed["reason"] == "source_revision_changed" and changed["fields"] == []
    assert (await client.post(read_path + "/calculate", headers=auth)).status_code == 409
    revised = await client.post(f"/api/v1/well-architectures/{art}/revisions", headers=auth, json={
        "capacity_inputs": body["capacity_inputs"], "section_links": body["section_links"],
        "expected_current_version": 1, "change_reason": "Reconfirm changed source"})
    assert revised.status_code == 201, revised.text
    listed = await client.get(f"/api/v1/well-architectures/{art}/revisions", headers=auth)
    assert listed.status_code == 200 and [r["version"]["version"] for r in listed.json()["items"]] == [2, 1]
    assert listed.json()["items"][1]["changed_sources"][0]["reason"] == "source_revision_changed"


async def test_calculation_serializes_concurrent_master_update_sqlite(client, monkeypatch):
    import asyncio

    from drillai.api.routers import well_architecture

    _, well, bore, section = await _create_well(client)
    auth = headers("well_manager")
    section_path = f"/api/v1/wellbores/{bore}/sections/{section}"
    assert (await client.patch(section_path, headers=auth, json={"planned_top_md_si": 0, "planned_bottom_md_si": 1000, "hole_diameter_si": 0.216})).status_code == 200
    body = {"title": "Concurrency", "wellbore_id": bore, "capacity_inputs": {"elements": [
        {"kind": "hole", "from_depth_si": 0, "to_depth_si": 1000, "od_si": 0.216},
        {"kind": "drillpipe", "from_depth_si": 0, "to_depth_si": 1000, "od_si": 0.127, "id_si": 0.1}]},
        "section_links": [{"element_index": 0, "section_id": section, "kind": "hole"}]}
    created = await client.post(f"/api/v1/wells/{well}/well-architectures", headers=auth, json=body)
    assert created.status_code == 201, created.text
    item = created.json()
    art, rev = item["artifact"]["id"], item["version"]["id"]
    path = f"/api/v1/well-architectures/{art}/revisions/{rev}"
    entered, release = asyncio.Event(), asyncio.Event()
    real_execute = well_architecture.execute_engine
    async def delayed(*args, **kwargs):
        entered.set()
        await asyncio.wait_for(release.wait(), 5)
        return await real_execute(*args, **kwargs)
    monkeypatch.setattr(well_architecture, "execute_engine", delayed)
    calculation = asyncio.create_task(client.post(path + "/calculate", headers=auth))
    await asyncio.wait_for(entered.wait(), 5)
    edit = asyncio.create_task(client.patch(section_path, headers=auth, json={"hole_diameter_si": 0.23}))
    await asyncio.sleep(0.1)
    assert not edit.done(), "master edit must wait while the calculation holds the SQLite write lock"
    release.set()
    calculated, updated = await asyncio.gather(calculation, edit)
    assert calculated.status_code == 201, calculated.text
    assert updated.status_code == 200, updated.text
    assert (await client.get(path, headers=auth)).json()["changed_sources"][0]["reason"] == "source_fields_changed"


async def test_architecture_run_populates_program_and_stale_source_blocks_export(client):
    _, well, bore, section = await _create_well(client)
    auth = headers("well_manager")
    section_path = f"/api/v1/wellbores/{bore}/sections/{section}"
    assert (await client.patch(section_path, headers=auth, json={"planned_top_md_si": 0, "planned_bottom_md_si": 1000, "hole_diameter_si": 0.216})).status_code == 200
    architecture = await client.post(f"/api/v1/wells/{well}/well-architectures", headers=auth, json={
        "title": "Synthetic linked draft", "wellbore_id": bore, "capacity_inputs": {"elements": [
            {"kind": "hole", "from_depth_si": 0, "to_depth_si": 1000, "od_si": 0.216},
            {"kind": "drillpipe", "from_depth_si": 0, "to_depth_si": 1000, "od_si": 0.127, "id_si": 0.1}], "current_depth_si": 1000},
        "section_links": [{"element_index": 0, "section_id": section, "kind": "hole"}]})
    assert architecture.status_code == 201, architecture.text
    arch = architecture.json()
    aid, rid = arch["artifact"]["id"], arch["version"]["id"]
    calc = await client.post(f"/api/v1/well-architectures/{aid}/revisions/{rid}/calculate", headers=auth)
    assert calc.status_code == 201, calc.text
    run_id = calc.json()["engine_run_id"]
    program = await client.post(f"/api/v1/wells/{well}/engineering-products/generate-well-design-draft", headers=auth,
        json={"title": "Synthetic program", "wellbore_id": bore, "architecture_id": aid, "architecture_run_id": run_id})
    assert program.status_code == 201, program.text
    item = program.json()
    art, version = item["artifact"]["id"], item["version"]["id"]
    assert item["version"]["payload"]["architecture_snapshot"]["engine_run_id"] == run_id
    basis = item["version"]["payload"]["design_basis"]
    assert any(b["topic"] == "architecture_capacity_scenario" and b["source_references"][0]["id"] == run_id for b in basis)
    path = f"/api/v1/engineering-products/{art}/versions/{version}"
    detail = await client.get(path, headers=auth)
    assert detail.status_code == 200 and detail.json()["architecture_current"] is True, detail.text
    assert (await client.patch(section_path, headers=auth, json={"hole_diameter_si": 0.23})).status_code == 200
    detail = await client.get(path, headers=auth)
    assert detail.json()["architecture_current"] is False
    validation = await client.post(path + "/validate", headers=auth)
    assert validation.status_code == 200, validation.text
    assert any(f["code"] == "architecture_snapshot_stale" for f in validation.json()["validation"]["findings"])
    export = await client.get(path + "/exports/json", headers=auth)
    assert export.status_code == 409
    rejected = await client.post(f"/api/v1/wells/{well}/engineering-products/generate-well-design-draft", headers=auth,
        json={"title": "Stale architecture", "wellbore_id": bore, "architecture_id": aid, "architecture_run_id": run_id})
    assert rejected.status_code == 409


async def test_stale_architecture_propagates_to_linked_procedure(client, db):
    from sqlalchemy import select
    from tests.api.test_engineering_products_api import _procedure_payload

    from drillai.db.models import ArtifactVersion

    _, well, bore, section = await _create_well(client)
    auth = headers("well_manager")
    path = f"/api/v1/wellbores/{bore}/sections/{section}"
    assert (await client.patch(path, headers=auth, json={"planned_top_md_si": 0, "planned_bottom_md_si": 1000, "hole_diameter_si": 0.216})).status_code == 200
    created = await client.post(f"/api/v1/wells/{well}/well-architectures", headers=auth, json={
        "title": "Synthetic architecture", "wellbore_id": bore, "capacity_inputs": {"elements": [
            {"kind": "hole", "from_depth_si": 0, "to_depth_si": 1000, "od_si": 0.216},
            {"kind": "drillpipe", "from_depth_si": 0, "to_depth_si": 1000, "od_si": 0.127, "id_si": 0.1}]},
        "section_links": [{"element_index": 0, "section_id": section, "kind": "hole"}]})
    assert created.status_code == 201, created.text
    arch = created.json()
    calc = await client.post(f"/api/v1/well-architectures/{arch['artifact']['id']}/revisions/{arch['version']['id']}/calculate", headers=auth)
    assert calc.status_code == 201, calc.text
    program = await client.post(f"/api/v1/wells/{well}/engineering-products/generate-well-design-draft", headers=auth, json={
        "title": "Synthetic program", "wellbore_id": bore, "architecture_id": arch["artifact"]["id"],
        "architecture_run_id": calc.json()["engine_run_id"]})
    assert program.status_code == 201, program.text
    # Arrange a synthetic approved program solely to exercise downstream invalidation; this does not
    # bypass or test the real approval process and grants no engineering authorization.
    async with db.session() as session:
        row = (await session.execute(select(ArtifactVersion).where(ArtifactVersion.id == program.json()["version"]["id"]))).scalar_one()
        row.state = "approved"
    procedure = await client.post(f"/api/v1/wells/{well}/engineering-products", headers=auth, json={
        "kind": "procedure", "title": "Synthetic procedure", "wellbore_id": bore,
        "payload": _procedure_payload(), "linked_program_version_id": program.json()["version"]["id"]})
    assert procedure.status_code == 201, procedure.text
    proc = procedure.json()
    proc_path = f"/api/v1/engineering-products/{proc['artifact']['id']}/versions/{proc['version']['id']}"
    assert (await client.patch(path, headers=auth, json={"hole_diameter_si": 0.23})).status_code == 200
    detail = await client.get(proc_path, headers=auth)
    assert detail.status_code == 200 and detail.json()["linked_program_current_state"] == "missing"
    assert (await client.get(proc_path + "/exports/json", headers=auth)).status_code == 409
    validation = await client.post(proc_path + "/validate", headers=auth)
    assert validation.status_code == 200 and validation.json()["validation"]["state"] == "blocked"
