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
    created = await client.post(f"/api/v1/wells/{well}/well-architectures", json=payload, headers=auth)
    assert created.status_code == 201, created.text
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
