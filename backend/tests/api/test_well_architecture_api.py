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
    historical_replay = await client.post(f"/api/v1/wells/{well}/well-architectures", json=payload, headers=keyed_auth)
    assert historical_replay.status_code == 201 and historical_replay.json()["changed_sources"] == []
    assert (await client.get(f"/api/v1/well-architectures/{art}/revisions/{rev}", headers=auth)).json()["changed_sources"]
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
    # Create the refreshed source and run, then rebind the existing program without
    # changing manual narrative. No historical payload or approval is modified.
    arch_body = {"expected_current_version": 1, "change_reason": "Refresh geometry", "capacity_inputs": {
        "elements": [{"kind": "hole", "from_depth_si": 0, "to_depth_si": 1000, "od_si": 0.23},
                     {"kind": "drillpipe", "from_depth_si": 0, "to_depth_si": 1000, "od_si": 0.127, "id_si": 0.1}],
        "current_depth_si": 1000}, "section_links": [{"element_index": 0, "section_id": section, "kind": "hole"}]}
    new_arch = await client.post(f"/api/v1/well-architectures/{aid}/revisions", headers=auth, json=arch_body)
    assert new_arch.status_code == 201, new_arch.text
    new_run = await client.post(f"/api/v1/well-architectures/{aid}/revisions/{new_arch.json()['version']['id']}/calculate", headers=auth)
    assert new_run.status_code == 201, new_run.text
    def editable(value):
        if isinstance(value, list):
            return [editable(item) for item in value]
        if isinstance(value, dict):
            return {key: editable(item) for key, item in value.items()
                    if key not in {"value_si", "canonical_unit", "entered_by", "entered_at"}}
        return value
    edited = editable(item["version"]["payload"])
    edited["objectives"] = [{"sequence": 1, "statement": "Engineer-authored objective"}]
    edited["risks"] = [{"sequence": 1, "hazard": "Engineer-authored risk", "contingency": "Review"}]
    revision_path = f"/api/v1/engineering-products/{art}/versions"
    body = {"expected_current_version": 1, "change_reason": "Refresh linked design", "payload": edited,
            "refresh_well_design": True, "architecture_id": aid, "architecture_run_id": new_run.json()["engine_run_id"]}
    invalid = await client.post(revision_path, headers=auth, json={**body, "architecture_run_id": run_id})
    assert invalid.status_code in {409, 422}, invalid.text
    modified = editable(edited)
    next(x for x in modified["design_basis"] if x["topic"] == "architecture_capacity_scenario")["statement"] = "Manual override"
    conflict = await client.post(revision_path, headers=auth, json={**body, "payload": modified})
    assert conflict.status_code == 409, conflict.text
    saved = await client.post(revision_path, headers=auth, json=body)
    assert saved.status_code == 201, saved.text
    fresh = saved.json()["version"]
    assert fresh["payload"]["architecture_snapshot"]["engine_run_id"] == new_run.json()["engine_run_id"]
    assert fresh["payload"]["sections"][0]["hole_diameter"]["value_si"] == 0.23
    assert fresh["payload"]["objectives"][0]["statement"] == "Engineer-authored objective"
    assert fresh["payload"]["risks"][0]["hazard"] == "Engineer-authored risk"
    read_new = await client.get(f"/api/v1/engineering-products/{art}/versions/{fresh['id']}", headers=auth)
    assert read_new.status_code == 200 and read_new.json()["architecture_current"] is True, read_new.text
    read_old = await client.get(path, headers=auth)
    assert read_old.status_code == 200 and read_old.json()["version"]["payload"]["architecture_snapshot"]["engine_run_id"] == run_id


async def test_stale_architecture_propagates_to_linked_procedure(client):
    from tests.api.test_engineering_products_api import _approve, _procedure_payload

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
    program = await client.post(f"/api/v1/wells/{well}/engineering-products/generate-well-design-draft", headers=headers("engineer"), json={
        "title": "Synthetic program", "wellbore_id": bore, "architecture_id": arch["artifact"]["id"],
        "architecture_run_id": calc.json()["engine_run_id"]})
    assert program.status_code == 201, program.text
    # Exercise the real three-actor workflow with synthetic references. Structural checks cannot
    # establish whether any referenced calculation is actually relevant to a claimed discipline.
    def editable(value):
        if isinstance(value, list):
            return [editable(item) for item in value]
        if isinstance(value, dict):
            return {key: editable(item) for key, item in value.items()
                    if key not in {"value_si", "canonical_unit", "entered_by", "entered_at"}}
        return value
    body = editable(program.json()["version"]["payload"])
    body["objectives"] = [{"sequence": 1, "statement": "Synthetic test only"}]
    for basis in body["design_basis"]:
        if basis["topic"].startswith("well_design_"):
            basis.update(basis="reported", statement="Synthetic fixture reference, not engineering evidence",
                         reason=None, source_references=[{"kind": "engine_run", "id": calc.json()["engine_run_id"]}])
    revised = await client.post(f"/api/v1/engineering-products/{program.json()['artifact']['id']}/versions", headers=headers("engineer"),
        json={"expected_current_version": 1, "change_reason": "Synthetic approval test", "payload": body})
    assert revised.status_code == 201, revised.text
    approved = revised.json()["version"]
    await _approve(client, program.json()["artifact"]["id"], approved["id"])
    procedure = await client.post(f"/api/v1/wells/{well}/engineering-products", headers=headers("engineer"), json={
        "kind": "procedure", "title": "Synthetic procedure", "wellbore_id": bore,
        "payload": _procedure_payload(), "linked_program_version_id": approved["id"]})
    assert procedure.status_code == 201, procedure.text
    proc = procedure.json()
    proc_path = f"/api/v1/engineering-products/{proc['artifact']['id']}/versions/{proc['version']['id']}"
    # Casing grade is not an architecture geometry field, but it is a well-design dependency.
    assert (await client.patch(path, headers=auth, json={"casing_grade": "Synthetic changed grade"})).status_code == 200
    assert (await client.get(proc_path, headers=auth)).json()["linked_program_current_state"] == "approved"
    assert (await client.get(proc_path + "/exports/json", headers=auth)).status_code == 409
    assert (await client.patch(path, headers=auth, json={"casing_grade": None})).status_code == 200
    assert (await client.patch(path, headers=auth, json={"hole_diameter_si": 0.23})).status_code == 200
    detail = await client.get(proc_path, headers=auth)
    assert detail.status_code == 200 and detail.json()["linked_program_current_state"] == "approved"
    assert detail.json()["linked_program_eligibility_reason"] == "source_stale_or_integrity_unverified"
    assert (await client.get(proc_path + "/exports/json", headers=auth)).status_code == 409
    validation = await client.post(proc_path + "/validate", headers=auth)
    assert validation.status_code == 200 and validation.json()["validation"]["state"] == "blocked"


@pytest.mark.postgres
async def test_postgres_calculation_serializes_master_section_change(postgres_url, tmp_path, monkeypatch):
    """Separate HTTP transactions on real PostgreSQL; not proof of every lock order."""
    import asyncio

    import httpx
    import pgserver

    from drillai.api.app import _warm_registries, create_app
    from drillai.api.routers import well_architecture
    from drillai.core.config import Settings

    data_dir = tmp_path / "architecture-postgres"
    data_dir.mkdir()
    server = pgserver.get_server(str(data_dir))
    url = server.get_uri().replace("postgresql://", "postgresql+asyncpg://")
    app = create_app(Settings(_env_file=None, environment="test", auth_enabled=False,
                              database_url=url, blob_backend="memory", scheduler_enabled=False))
    app.state.catalogues = _warm_registries()
    await app.state.database.create_all()
    entered, release = asyncio.Event(), asyncio.Event()
    real_execute = well_architecture.execute_engine

    async def delayed(*args, **kwargs):
        entered.set()
        await asyncio.wait_for(release.wait(), timeout=15)
        return await real_execute(*args, **kwargs)

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
            _, well, bore, section = await _create_well(http, name="PG architecture lock")
            auth = headers("well_manager")
            section_path = f"/api/v1/wellbores/{bore}/sections/{section}"
            assert (await http.patch(section_path, headers=auth, json={"planned_top_md_si": 0, "planned_bottom_md_si": 1000, "hole_diameter_si": 0.216})).status_code == 200
            created = await http.post(f"/api/v1/wells/{well}/well-architectures", headers=auth, json={
                "title": "PG synthetic", "wellbore_id": bore, "capacity_inputs": {"elements": [
                    {"kind": "hole", "from_depth_si": 0, "to_depth_si": 1000, "od_si": 0.216},
                    {"kind": "drillpipe", "from_depth_si": 0, "to_depth_si": 1000, "od_si": 0.127, "id_si": 0.1}]},
                "section_links": [{"element_index": 0, "section_id": section, "kind": "hole"}]})
            assert created.status_code == 201, created.text
            item = created.json()
            path = f"/api/v1/well-architectures/{item['artifact']['id']}/revisions/{item['version']['id']}"
            monkeypatch.setattr(well_architecture, "execute_engine", delayed)
            calculation = asyncio.create_task(http.post(path + "/calculate", headers=auth))
            edit = None
            try:
                await asyncio.wait_for(entered.wait(), timeout=15)
                edit = asyncio.create_task(http.patch(section_path, headers=auth, json={"hole_diameter_si": 0.23}))
                await asyncio.sleep(0.2)
                assert not edit.done(), "the master edit must wait for the held PostgreSQL row lock"
            finally:
                release.set()
            result = await calculation
            assert result.status_code == 201, result.text
            assert edit is not None
            updated = await edit
            assert updated.status_code == 200, updated.text
            assert (await http.get(path, headers=auth)).json()["changed_sources"][0]["reason"] == "source_fields_changed"
    finally:
        release.set()
        await app.state.database.dispose()
        server.cleanup()


async def test_physical_architecture_run_program_and_revision_history(client):
    """One physical artifact, exact run provenance, program binding and stale revision."""
    from tests.engines.test_multi_annulus import component
    _, well, bore, section = await _create_well(client)
    auth = headers('well_manager')
    path = f'/api/v1/wellbores/{bore}/sections/{section}'
    assert (await client.patch(path, headers=auth, json={'planned_top_md_si': 0, 'planned_bottom_md_si': 1000, 'hole_diameter_si': .4})).status_code == 200
    components = [component('h', 'hole', 'hole', 0, 1000, .4),
                  component('c', 'casing', 'casing', 0, 800, .3, .27),
                  component('p', 'pipe', 'drillpipe', 0, 1000, .1, .08)]
    body = {'title': 'Physical', 'wellbore_id': bore, 'physical_inputs': {'components': components, 'geometry_complete_declared': True, 'cement_stages': [{'stage_id': 'cement1', 'annulus_id': 'pipe::casing', 'from_depth_si': 100, 'to_depth_si': 300, 'excess_fraction': .1, 'basis': 'Synthetic stated excess'}]},
            'section_links': [{'element_index': 0, 'section_id': section, 'kind': 'hole'}]}
    created = await client.post(f'/api/v1/wells/{well}/well-architectures', headers=auth, json=body)
    assert created.status_code == 201, created.text
    aid, rid = created.json()['artifact']['id'], created.json()['version']['id']
    calc = await client.post(f'/api/v1/well-architectures/{aid}/revisions/{rid}/calculate', headers=auth)
    assert calc.status_code == 201, calc.text
    result = calc.json()
    assert result['engine_key'] == 'wellbore.multi_annulus_capacity'
    assert {x['annulus_id'] for x in result['result']['annulus_totals']} == {'pipe::casing', 'casing::hole', 'pipe::hole'}
    import math
    stage = result['result']['cement_stages'][0]
    assert stage['required_slurry_volume_si'] == pytest.approx(math.pi / 4 * (.27**2 - .1**2) * 200 * 1.1)
    assert stage['spacer_volume_si'] is None and stage['displacement_volume_si'] is None
    program = await client.post(f'/api/v1/wells/{well}/engineering-products/generate-well-design-draft', headers=auth,
        json={'title': 'Physical design', 'wellbore_id': bore, 'architecture_id': aid, 'architecture_run_id': result['engine_run_id']})
    assert program.status_code == 201, program.text
    item = program.json()
    basis = item['version']['payload']['design_basis']
    assert any('pipe::casing' in b['statement'] and b['topic'] == 'architecture_capacity_scenario' for b in basis)
    pv = item['version']['id']
    pid = item['artifact']['id']
    assert (await client.get(f'/api/v1/engineering-products/{pid}/versions/{pv}', headers=auth)).json()['architecture_current'] is True
    components[2]['od_si'] = .11
    revised = await client.post(f'/api/v1/well-architectures/{aid}/revisions', headers=auth, json={
        'expected_current_version': 1, 'change_reason': 'Change declared pipe', 'physical_inputs': body['physical_inputs'], 'section_links': body['section_links']})
    assert revised.status_code == 201, revised.text
    old = await client.get(f'/api/v1/well-architectures/{aid}/revisions/{rid}', headers=auth)
    assert old.status_code == 200 and old.json()['runs'][0]['id'] == result['engine_run_id']
    assert (await client.get(f'/api/v1/engineering-products/{pid}/versions/{pv}', headers=auth)).json()['architecture_current'] is False
    assert (await client.get(f'/api/v1/engineering-products/{pid}/versions/{pv}/exports/json', headers=auth)).status_code == 409
