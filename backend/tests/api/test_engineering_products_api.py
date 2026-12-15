"""API/database integration for scoped, versioned drilling programs and controlled procedures."""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import select
from tests.api.conftest import headers

from drillai.db.models import Artifact, AuditLog

pytestmark = pytest.mark.asyncio


def _quantity(value: float, unit: str, dimension: str = "length") -> dict:
    return {
        "state": "known",
        "dimension": dimension,
        "value": value,
        "unit": unit,
        "source_kind": "operator_entered",
    }


def _program_payload(section_id: str) -> dict:
    return {
        "purpose": "Synthetic authoring-workflow fixture; not a field program.",
        "objectives": [{"sequence": 1, "statement": "Retain the explicitly entered synthetic target."}],
        "design_basis": [
            {
                "topic": "synthetic_fixture",
                "statement": "No field data was supplied to this test.",
                "basis": "unknown",
                "reason": "Test fixture intentionally contains no operating evidence.",
            }
        ],
        "sections": [
            {
                "sequence": 1,
                "name": "Synthetic test section",
                "section_id": section_id,
                "hole_diameter": _quantity(8.5, "in"),
                "planned_md_from": _quantity(0.0, "m"),
                "planned_md_to": _quantity(2000.0, "m"),
                "mud_density_min": _quantity(9.0, "ppg", "density"),
                "mud_density_max": _quantity(12.0, "ppg", "density"),
                "operating_parameters": [
                    {
                        "key": "flow_rate",
                        "label": "Synthetic test flow rate",
                        "value": _quantity(800.0, "gpm", "volume_flow"),
                    }
                ],
                "planned_operations": [
                    {
                        "sequence": 1,
                        "activity": "Synthetic test activity",
                        "purpose": "Workflow coverage only; not an operating instruction.",
                        "acceptance_criteria": ["Use only approved, independently reviewed design inputs."],
                    }
                ],
            }
        ],
    }


def _procedure_payload() -> dict:
    return {
        "purpose": "Synthetic controlled-procedure workflow fixture.",
        "scope_statement": "Test-only scope; not an operating procedure.",
        "prerequisites": [
            {
                "sequence": 1,
                "requirement": "A human reviewer verifies the exact revision reference.",
                "verification": "Compare the version ID and content hash in the controlled record.",
            }
        ],
        "steps": [
            {
                "sequence": 1,
                "title": "Verify the test record",
                "instruction": "Read the versioned test record only; do not perform field work.",
                "responsible_role": "test_reviewer",
                "preconditions": ["The fixture identifies itself as synthetic."],
                "hazards": ["The test record could be mistaken for an approved field instruction."],
                "control_measures": ["Keep the synthetic/not-accepted label visible."],
                "verification_criteria": ["The immutable revision ID and hash are present."],
                "response_if_not_met": "Stop this test workflow and record the mismatch.",
                "hold_point": True,
            }
        ],
        "stop_work_conditions": [
            {
                "sequence": 1,
                "trigger": "A reader treats the synthetic record as field authorization.",
                "immediate_response": "Stop; this record grants no operational authority.",
                "escalation_role": "test_reviewer",
            }
        ],
    }


async def _create_well(client, *, name: str = "Engineering product API test") -> tuple[str, str, str, str]:
    manager = headers("well_manager")
    project = await client.post("/api/v1/projects", json={"name": f"{name} project"}, headers=manager)
    assert project.status_code == 201, project.text
    well = await client.post(
        "/api/v1/wells",
        json={"project_id": project.json()["id"], "name": name, "well_type": "development_producer"},
        headers=manager,
    )
    assert well.status_code == 201, well.text
    well_id = well.json()["id"]
    wellbore = await client.post(
        f"/api/v1/wells/{well_id}/wellbores",
        json={"name": "Synthetic main bore", "purpose": "original", "planned_td_md_si": 2500.0},
        headers=manager,
    )
    assert wellbore.status_code == 201, wellbore.text
    section = await client.post(
        f"/api/v1/wellbores/{wellbore.json()['id']}/sections",
        json={"sequence": 1, "name": "Synthetic section", "kind": "intermediate"},
        headers=manager,
    )
    assert section.status_code == 201, section.text
    return project.json()["id"], well_id, wellbore.json()["id"], section.json()["id"]


async def _approve(client, artifact_id: str, version_id: str) -> dict:
    validated = await client.post(
        f"/api/v1/engineering-products/{artifact_id}/versions/{version_id}/validate",
        headers=headers("engineer"),
    )
    assert validated.status_code == 200, validated.text
    validation = validated.json()["validation"]
    assert validation["state"] in {"passed", "warnings"}
    assert validation["field_acceptance"] == "not_established"

    submitted = await client.post(
        f"/api/v1/engineering-products/{artifact_id}/versions/{version_id}/submit",
        headers=headers("drilling_supervisor"),
    )
    assert submitted.status_code == 202, submitted.text
    approval_id = submitted.json()["approval_request"]["id"]
    self_review = await client.post(
        f"/api/v1/engineering-products/{artifact_id}/versions/{version_id}/review",
        json={"notes": "This submitter must not review their own request."},
        headers=headers("drilling_supervisor"),
    )
    assert self_review.status_code == 409, self_review.text
    reviewed = await client.post(
        f"/api/v1/engineering-products/{artifact_id}/versions/{version_id}/review",
        json={"notes": "Synthetic independent-review check; not field acceptance."},
        headers=headers("well_manager"),
    )
    assert reviewed.status_code == 200, reviewed.text

    self_decision = await client.post(
        f"/api/v1/engineering-products/{artifact_id}/versions/{version_id}/decision",
        json={
            "approval_id": approval_id,
            "decision": "approved",
            "note": "Reviewer cannot decide this request.",
        },
        headers=headers("well_manager"),
    )
    assert self_decision.status_code == 409, self_decision.text
    decision = await client.post(
        f"/api/v1/engineering-products/{artifact_id}/versions/{version_id}/decision",
        json={
            "approval_id": approval_id,
            "decision": "approved",
            "note": "Approved only for this synthetic API workflow test; no operational authorization.",
        },
        headers=headers("well_manager,drilling_supervisor"),
    )
    assert decision.status_code == 200, decision.text
    return decision.json()


async def test_versioned_program_and_procedure_review_export_and_stale_link(client, db):
    project_id, well_id, wellbore_id, section_id = await _create_well(client)
    payload = _program_payload(section_id)
    create_body = {
        "kind": "program",
        "title": "  Synthetic program v1  ",
        "code": " SYN-PROG-1 ",
        "project_id": project_id,
        "wellbore_id": wellbore_id,
        "payload": payload,
    }
    create_headers = headers("engineer", **{"Idempotency-Key": "synthetic-program-create-v1"})
    created = await client.post(
        f"/api/v1/wells/{well_id}/engineering-products",
        json=create_body,
        headers=create_headers,
    )
    assert created.status_code == 201, created.text
    created_json = created.json()
    artifact = created_json["artifact"]
    version = created_json["version"]
    assert artifact["title"] == "Synthetic program v1"
    assert artifact["code"] == "SYN-PROG-1"
    assert version["schema_key"] == "drilling_program"
    assert version["payload"]["sections"][0]["hole_diameter"]["value_si"] == pytest.approx(0.2159)
    assert version["content_hash"]

    replay = await client.post(
        f"/api/v1/wells/{well_id}/engineering-products",
        json=create_body,
        headers=create_headers,
    )
    assert replay.status_code == 201, replay.text
    assert replay.json()["artifact"]["id"] == artifact["id"]

    export_before_validation = await client.get(
        f"/api/v1/engineering-products/{artifact['id']}/versions/{version['id']}/exports/json",
        headers=headers("engineer"),
    )
    assert export_before_validation.status_code == 200, export_before_validation.text
    exported = export_before_validation.json()
    assert exported["revision"]["content_hash"] == version["content_hash"]
    assert exported["revision"]["field_acceptance"] == "not_established"
    assert exported["export_limits"]["operational_control"] == "not_available"

    approved_v1 = await _approve(client, artifact["id"], version["id"])
    assert approved_v1["version"]["state"] == "approved"
    assert approved_v1["artifact"]["status"] == "approved"
    assert approved_v1["version"]["content_hash"] == version["content_hash"]
    markdown = await client.get(
        f"/api/v1/engineering-products/{artifact['id']}/versions/{version['id']}/exports/markdown",
        headers=headers("engineer"),
    )
    assert markdown.status_code == 200, markdown.text
    assert "Synthetic program v1" in markdown.text
    assert "does not perform calculations" in markdown.text

    procedure_body = {
        "kind": "procedure",
        "title": "Synthetic procedure",
        "project_id": project_id,
        "wellbore_id": wellbore_id,
        "payload": _procedure_payload(),
        "linked_program_version_id": version["id"],
    }
    procedure_response = await client.post(
        f"/api/v1/wells/{well_id}/engineering-products",
        json=procedure_body,
        headers=headers("engineer", **{"Idempotency-Key": "synthetic-procedure-create-v1"}),
    )
    assert procedure_response.status_code == 201, procedure_response.text
    procedure = procedure_response.json()
    assert procedure["version"]["validation_summary"]["linked_program"]["version_id"] == version["id"]
    assert (
        procedure["version"]["validation_summary"]["linked_program"]["content_hash"]
        == version["content_hash"]
    )

    # A new approved program supersedes v1. The procedure continues to name v1 exactly and is blocked
    # until an author creates a new procedure revision with an explicit replacement reference.
    revision_path = f"/api/v1/engineering-products/{artifact['id']}/versions"
    competing_revisions = await asyncio.gather(
        client.post(
            revision_path,
            json={
                "expected_current_version": 1,
                "change_reason": "Synthetic concurrent candidate A; test exact-version supersession.",
                "payload": {**payload, "purpose": "Synthetic program revision candidate A; test data only."},
            },
            headers=headers("engineer", **{"Idempotency-Key": "synthetic-program-revision-v2-a"}),
        ),
        client.post(
            revision_path,
            json={
                "expected_current_version": 1,
                "change_reason": "Synthetic concurrent candidate B; test exact-version supersession.",
                "payload": {**payload, "purpose": "Synthetic program revision candidate B; test data only."},
            },
            headers=headers("engineer", **{"Idempotency-Key": "synthetic-program-revision-v2-b"}),
        ),
    )
    assert sorted(response.status_code for response in competing_revisions) == [201, 409], [
        (response.status_code, response.text) for response in competing_revisions
    ]
    revised_program = next(response for response in competing_revisions if response.status_code == 201)
    v2 = revised_program.json()["version"]
    procedure_path = (
        f"/api/v1/engineering-products/{procedure['artifact']['id']}/versions/{procedure['version']['id']}"
    )
    # Even while the historical revision retains its approval record, a newer draft means
    # it is not the current program. The old procedure stays readable but cannot be issued.
    pending = await client.get(procedure_path, headers=headers("engineer"))
    assert (
        pending.status_code == 200
        and pending.json()["linked_program_current_state"] == "approved"
        and pending.json()["linked_program_eligibility"] == "ineligible"
    )
    assert (
        await client.get(procedure_path + "/exports/json", headers=headers("engineer"))
    ).status_code == 409
    rejected_old_link = await client.post(
        f"/api/v1/wells/{well_id}/engineering-products", json=procedure_body, headers=headers("engineer")
    )
    assert rejected_old_link.status_code == 409, rejected_old_link.text
    await _approve(client, artifact["id"], v2["id"])

    stale_procedure = await client.post(
        f"/api/v1/engineering-products/{procedure['artifact']['id']}/versions/{procedure['version']['id']}/validate",
        headers=headers("engineer"),
    )
    assert stale_procedure.status_code == 200, stale_procedure.text
    stale_validation = stale_procedure.json()["validation"]
    assert stale_validation["state"] == "blocked"
    assert any(
        item["code"] == "linked_program_revision_not_currently_approved"
        for item in stale_validation["findings"]
    )
    assert (
        stale_procedure.json()["version"]["validation_summary"]["linked_program"]["version_id"]
        == version["id"]
    )
    relinked = await client.post(
        f"/api/v1/engineering-products/{procedure['artifact']['id']}/versions",
        headers=headers("engineer"),
        json={
            "expected_current_version": 1,
            "change_reason": "Relink after program approval",
            "payload": _procedure_payload(),
            "linked_program_version_id": v2["id"],
        },
    )
    assert relinked.status_code == 201, relinked.text
    next_procedure = relinked.json()["version"]
    assert next_procedure["validation_summary"]["linked_program"]["content_hash"] == v2["content_hash"]
    await _approve(client, procedure["artifact"]["id"], next_procedure["id"])
    next_path = f"/api/v1/engineering-products/{procedure['artifact']['id']}/versions/{next_procedure['id']}"
    output = await client.get(next_path + "/exports/json", headers=headers("engineer"))
    assert output.status_code == 200, output.text
    assert output.json()["revision"]["state"] == "approved"
    assert output.json()["revision"]["approved_by"] and output.json()["revision"]["reviewed_by"]
    assert output.json()["revision"]["approval_history"][0]["status"] == "approved"
    assert output.json()["revision"]["linked_program_snapshot"]["version_id"] == v2["id"]
    markdown_procedure = await client.get(next_path + "/exports/markdown", headers=headers("engineer"))
    assert (
        markdown_procedure.status_code == 200 and "## Review and approval history" in markdown_procedure.text
    )
    assert "Synthetic independent-review check" in markdown_procedure.text
    assert (await client.get(procedure_path, headers=headers("engineer"))).json()["version"][
        "id"
    ] == procedure["version"]["id"]

    history = await client.get(
        f"/api/v1/engineering-products/{artifact['id']}/versions", headers=headers("auditor")
    )
    assert history.status_code == 200, history.text
    by_number = {item["version"]: item for item in history.json()["items"]}
    assert by_number[1]["state"] == "superseded"
    assert by_number[1]["content_hash"] == version["content_hash"]
    assert by_number[2]["state"] == "approved"

    async with db.session_factory() as session:
        audit_rows = list(
            (
                await session.execute(
                    select(AuditLog).where(
                        AuditLog.org_id == artifact["org_id"],
                        AuditLog.resource_id.in_([artifact["id"], version["id"], v2["id"]]),
                    )
                )
            )
            .scalars()
            .all()
        )
    audit_actions = {row.action for row in audit_rows}
    assert {
        "artifact.draft",
        "artifact.validate",
        "artifact.submit",
        "artifact.review",
        "artifact.approve",
        "artifact.export",
    } <= audit_actions


async def test_program_schema_and_revision_lifecycle_reject_invalid_or_self_approved_drafts(client):
    project_id, well_id, wellbore_id, _section_id = await _create_well(client, name="Invalid product test")
    invalid_body = {
        "kind": "program",
        "title": "Empty structured program",
        "project_id": project_id,
        "wellbore_id": wellbore_id,
        "payload": {"objectives": [], "sections": []},
    }
    created = await client.post(
        f"/api/v1/wells/{well_id}/engineering-products",
        json=invalid_body,
        headers=headers("engineer"),
    )
    assert created.status_code == 201, created.text
    artifact = created.json()["artifact"]
    version = created.json()["version"]
    invalid = await client.post(
        f"/api/v1/engineering-products/{artifact['id']}/versions/{version['id']}/validate",
        headers=headers("engineer"),
    )
    assert invalid.status_code == 200, invalid.text
    assert invalid.json()["validation"]["state"] == "blocked"
    rejected_submit = await client.post(
        f"/api/v1/engineering-products/{artifact['id']}/versions/{version['id']}/submit",
        headers=headers("drilling_supervisor"),
    )
    assert rejected_submit.status_code == 422, rejected_submit.text

    wrong_scope = await client.post(
        f"/api/v1/wells/{well_id}/engineering-products",
        json={
            "kind": "program",
            "title": "Wrong section reference",
            "project_id": project_id,
            "wellbore_id": wellbore_id,
            "payload": _program_payload("section_not_in_this_well"),
        },
        headers=headers("engineer"),
    )
    assert wrong_scope.status_code == 404, wrong_scope.text


async def test_two_well_and_two_tenant_scope_isolation(fabric):
    alpha = fabric.alpha
    first_wellbore = alpha.wellbore_id
    first_section = alpha.section_id
    second_well_id = await fabric.add_well(alpha, "ALPHA-2-SYNTHETIC")
    second_wellbore = await fabric.add_wellbore(alpha, second_well_id, "Second synthetic bore")
    second_section = await fabric.add_section(alpha, second_wellbore, "Second synthetic section")

    created_ids: dict[str, str] = {}
    for well_id, wellbore_id, section_id, code in (
        (alpha.well_id, first_wellbore, first_section, "ALPHA-PROGRAM-1"),
        (second_well_id, second_wellbore, second_section, "ALPHA-PROGRAM-2"),
    ):
        response = await fabric.http.post(
            f"/api/v1/wells/{well_id}/engineering-products",
            json={
                "kind": "program",
                "title": f"Synthetic program for {code}",
                "code": code,
                "project_id": alpha.project_id,
                "wellbore_id": wellbore_id,
                "payload": _program_payload(section_id),
            },
            headers=alpha.headers,
        )
        assert response.status_code == 201, response.text
        created_ids[well_id] = response.json()["artifact"]["id"]

    for well_id, expected_id in created_ids.items():
        listed = await fabric.http.get(f"/api/v1/wells/{well_id}/engineering-products", headers=alpha.headers)
        assert listed.status_code == 200, listed.text
        assert listed.json()["total"] == 1
        assert [item["artifact"]["id"] for item in listed.json()["items"]] == [expected_id]

    mismatch = await fabric.http.post(
        f"/api/v1/wells/{alpha.well_id}/engineering-products",
        json={
            "kind": "program",
            "title": "Cross-well section reference must fail",
            "project_id": alpha.project_id,
            "wellbore_id": first_wellbore,
            "payload": _program_payload(second_section),
        },
        headers=alpha.headers,
    )
    assert mismatch.status_code == 422, mismatch.text

    bravo = await fabric.http.get(
        f"/api/v1/engineering-products/{created_ids[alpha.well_id]}",
        headers=fabric.bravo.headers,
    )
    assert bravo.status_code == 404, bravo.text
    cross_tenant_list = await fabric.http.get(
        f"/api/v1/wells/{alpha.well_id}/engineering-products",
        headers=fabric.bravo.headers,
    )
    assert cross_tenant_list.status_code == 404, cross_tenant_list.text

    async with fabric.session() as session:
        scoped = list(
            (
                await session.execute(
                    select(Artifact).where(
                        Artifact.id.in_(list(created_ids.values())),
                        Artifact.org_id == fabric.org_id(alpha),
                    )
                )
            )
            .scalars()
            .all()
        )
        assert {item.well_id for item in scoped} == set(created_ids)
        assert all(item.org_id == fabric.org_id(alpha) for item in scoped)


async def test_program_overlapping_hole_sections_are_blocked_before_submission(client):
    import copy

    project_id, well_id, wellbore_id, section_id = await _create_well(client, name="Overlapping sections")
    payload = _program_payload(section_id)
    payload["sections"][0]["planned_md_to"] = _quantity(1000, "m")
    second = copy.deepcopy(payload["sections"][0])
    second.update(
        sequence=2,
        name="Overlapping section",
        section_id=None,
        planned_md_from=_quantity(900, "m"),
        planned_md_to=_quantity(2000, "m"),
    )
    payload["sections"].append(second)
    created = await client.post(
        f"/api/v1/wells/{well_id}/engineering-products",
        json={
            "kind": "program",
            "title": "Synthetic overlap draft",
            "project_id": project_id,
            "wellbore_id": wellbore_id,
            "payload": payload,
        },
        headers=headers("engineer"),
    )
    assert created.status_code == 201, created.text
    artifact, version = created.json()["artifact"], created.json()["version"]
    path = f"/api/v1/engineering-products/{artifact['id']}/versions/{version['id']}"
    validated = await client.post(path + "/validate", headers=headers("engineer"))
    assert validated.status_code == 200, validated.text
    validation = validated.json()["validation"]
    assert validation["state"] == "blocked"
    assert any(item["code"] == "section_depth_overlap" for item in validation["findings"])
    rejected = await client.post(path + "/submit", headers=headers("drilling_supervisor"))
    assert rejected.status_code == 422, rejected.text


async def test_program_cannot_submit_with_outdated_validation_ruleset(client, db):
    from drillai.db.models import ArtifactVersion

    project_id, well_id, wellbore_id, section_id = await _create_well(client, name="Stale ruleset")
    created = await client.post(
        f"/api/v1/wells/{well_id}/engineering-products",
        json={
            "kind": "program",
            "title": "Ruleset test",
            "project_id": project_id,
            "wellbore_id": wellbore_id,
            "payload": _program_payload(section_id),
        },
        headers=headers("engineer"),
    )
    assert created.status_code == 201, created.text
    artifact, version = created.json()["artifact"], created.json()["version"]
    path = f"/api/v1/engineering-products/{artifact['id']}/versions/{version['id']}"
    validated = await client.post(path + "/validate", headers=headers("engineer"))
    assert validated.status_code == 200, validated.text
    async with db.session() as session:
        stored = (
            await session.execute(select(ArtifactVersion).where(ArtifactVersion.id == version["id"]))
        ).scalar_one()
        summary = dict(stored.validation_summary)
        summary["validation"] = {**summary["validation"], "ruleset": "drillai.program-structure.v0"}
        stored.validation_summary = summary
    rejected = await client.post(path + "/submit", headers=headers("drilling_supervisor"))
    assert rejected.status_code == 409, rejected.text
    refreshed = await client.post(path + "/validate", headers=headers("engineer"))
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["validation"]["ruleset"] == "drillai.program-structure.v5"
    accepted = await client.post(path + "/submit", headers=headers("drilling_supervisor"))
    assert accepted.status_code == 202, accepted.text


async def test_in_review_program_rejects_outdated_rules_until_revalidated(client, db):
    from drillai.db.models import ArtifactVersion

    project_id, well_id, wellbore_id, section_id = await _create_well(client, name="Stale review")
    created = await client.post(
        f"/api/v1/wells/{well_id}/engineering-products",
        json={
            "kind": "program",
            "title": "Ruleset review test",
            "project_id": project_id,
            "wellbore_id": wellbore_id,
            "payload": _program_payload(section_id),
        },
        headers=headers("engineer"),
    )
    assert created.status_code == 201, created.text
    artifact, version = created.json()["artifact"], created.json()["version"]
    path = f"/api/v1/engineering-products/{artifact['id']}/versions/{version['id']}"
    assert (await client.post(path + "/validate", headers=headers("engineer"))).status_code == 200
    submitted = await client.post(path + "/submit", headers=headers("drilling_supervisor"))
    assert submitted.status_code == 202
    old_approval_id = submitted.json()["approval_request"]["id"]
    async with db.session() as session:
        stored = (
            await session.execute(select(ArtifactVersion).where(ArtifactVersion.id == version["id"]))
        ).scalar_one()
        summary = dict(stored.validation_summary)
        summary["validation"] = {**summary["validation"], "ruleset": "drillai.program-structure.v1"}
        stored.validation_summary = summary
    review_body = {"notes": "Synthetic review only, not field acceptance."}
    rejected = await client.post(path + "/review", headers=headers("well_manager"), json=review_body)
    assert rejected.status_code == 409, rejected.text
    withdrawn = await client.post(
        path + "/withdraw",
        headers=headers("drilling_supervisor"),
        json={"reason": "Validation rules changed; restart independent review."},
    )
    assert withdrawn.status_code == 200, withdrawn.text
    assert withdrawn.json()["version"]["state"] == "draft"
    assert withdrawn.json()["approval_request"]["status"] == "cancelled"
    assert withdrawn.json()["approval_request"]["id"] == old_approval_id
    revalidated = await client.post(path + "/validate", headers=headers("engineer"))
    assert revalidated.status_code == 200, revalidated.text
    assert revalidated.json()["validation"]["ruleset"] == "drillai.program-structure.v5"
    resubmitted = await client.post(path + "/submit", headers=headers("drilling_supervisor"))
    assert resubmitted.status_code == 202, resubmitted.text
    assert resubmitted.json()["approval_request"]["id"] != old_approval_id
    detail = await client.get(path, headers=headers("engineer"))
    assert detail.status_code == 200, detail.text
    history = detail.json()["approval_history"]
    assert {item["id"] for item in history} == {old_approval_id, resubmitted.json()["approval_request"]["id"]}
    assert next(item for item in history if item["id"] == old_approval_id)["status"] == "cancelled"
    reviewed = await client.post(path + "/review", headers=headers("well_manager"), json=review_body)
    assert reviewed.status_code == 200, reviewed.text


async def test_withdrawal_preserves_review_history_and_requires_new_authorization(client, db):
    from drillai.db.models import ApprovalRequest

    project_id, well_id, wellbore_id, section_id = await _create_well(client, name="Withdraw review")
    created = await client.post(
        f"/api/v1/wells/{well_id}/engineering-products",
        json={
            "kind": "program",
            "title": "Withdrawal history",
            "project_id": project_id,
            "wellbore_id": wellbore_id,
            "payload": _program_payload(section_id),
        },
        headers=headers("engineer"),
    )
    assert created.status_code == 201, created.text
    artifact, version = created.json()["artifact"], created.json()["version"]
    path = f"/api/v1/engineering-products/{artifact['id']}/versions/{version['id']}"
    assert (await client.post(path + "/validate", headers=headers("engineer"))).status_code == 200
    submitted = await client.post(path + "/submit", headers=headers("drilling_supervisor"))
    assert submitted.status_code == 202, submitted.text
    old_id = submitted.json()["approval_request"]["id"]
    reviewed = await client.post(
        path + "/review",
        headers=headers("well_manager"),
        json={"notes": "Synthetic review to retain in history."},
    )
    assert reviewed.status_code == 200, reviewed.text
    forbidden = await client.post(
        path + "/withdraw", headers=headers("engineer"), json={"reason": "No permission."}
    )
    assert forbidden.status_code == 403, forbidden.text
    withdrawn = await client.post(
        path + "/withdraw",
        headers=headers("drilling_supervisor"),
        json={"reason": "Restart review after revised validation."},
    )
    assert withdrawn.status_code == 200, withdrawn.text
    assert withdrawn.json()["version"]["reviewed_by"] is None
    assert withdrawn.json()["version"]["validation_summary"].get("validation") is None
    async with db.session() as session:
        old = (
            await session.execute(select(ApprovalRequest).where(ApprovalRequest.id == old_id))
        ).scalar_one()
        assert old.status == "cancelled"
        assert old.request_payload["review"]["notes"] == "Synthetic review to retain in history."
        assert old.request_payload["withdrawal"]["reason"] == "Restart review after revised validation."
        assert old.request_payload["withdrawn_validation"]["ruleset"] == "drillai.program-structure.v5"
        audit = (
            (
                await session.execute(
                    select(AuditLog).where(
                        AuditLog.org_id == artifact["org_id"],
                        AuditLog.resource_id == version["id"],
                        AuditLog.action == "artifact.withdraw",
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(audit) == 1
    repeated = await client.post(
        path + "/withdraw", headers=headers("drilling_supervisor"), json={"reason": "Repeat"}
    )
    assert repeated.status_code == 409
    resubmit_without_validation = await client.post(path + "/submit", headers=headers("drilling_supervisor"))
    assert resubmit_without_validation.status_code == 409
    old_decision = await client.post(
        path + "/decision",
        headers=headers("well_manager,drilling_supervisor"),
        json={"approval_id": old_id, "decision": "approved", "note": "Stale"},
    )
    assert old_decision.status_code == 409


async def _submitted_program_for_transition_test(client):
    project_id, well_id, wellbore_id, section_id = await _create_well(client, name="Concurrent review")
    created = await client.post(
        f"/api/v1/wells/{well_id}/engineering-products",
        json={
            "kind": "program",
            "title": "Synthetic concurrent review",
            "project_id": project_id,
            "wellbore_id": wellbore_id,
            "payload": _program_payload(section_id),
        },
        headers=headers("engineer"),
    )
    assert created.status_code == 201, created.text
    artifact, version = created.json()["artifact"], created.json()["version"]
    path = f"/api/v1/engineering-products/{artifact['id']}/versions/{version['id']}"
    assert (await client.post(path + "/validate", headers=headers("engineer"))).status_code == 200
    submitted = await client.post(path + "/submit", headers=headers("drilling_supervisor"))
    assert submitted.status_code == 202, submitted.text
    return artifact, version, path, submitted.json()["approval_request"]["id"]


@pytest.mark.parametrize("competitor", ["decision", "review", "withdraw"])
async def test_competing_withdrawal_transitions_keep_one_consistent_record(client, db, competitor):
    from drillai.db.models import ApprovalRequest, ArtifactVersion

    artifact, version, path, approval_id = await _submitted_program_for_transition_test(client)
    if competitor == "decision":
        reviewed = await client.post(
            path + "/review", headers=headers("well_manager"), json={"notes": "Independent synthetic review."}
        )
        assert reviewed.status_code == 200, reviewed.text

    async def withdraw():
        return await client.post(
            path + "/withdraw",
            headers=headers("drilling_supervisor"),
            json={"reason": "Concurrent synthetic withdrawal."},
        )

    async def competing():
        if competitor == "decision":
            return await client.post(
                path + "/decision",
                headers=headers("well_manager,drilling_supervisor"),
                json={"approval_id": approval_id, "decision": "approved", "note": "Synthetic decision only."},
            )
        if competitor == "review":
            return await client.post(
                path + "/review",
                headers=headers("well_manager"),
                json={"notes": "Concurrent independent synthetic review."},
            )
        return await withdraw()

    first, second = await asyncio.gather(withdraw(), competing())
    async with db.session() as session:
        actual_artifact = (
            await session.execute(select(Artifact).where(Artifact.id == artifact["id"]))
        ).scalar_one()
        actual_version = (
            await session.execute(select(ArtifactVersion).where(ArtifactVersion.id == version["id"]))
        ).scalar_one()
        approval = (
            await session.execute(select(ApprovalRequest).where(ApprovalRequest.id == approval_id))
        ).scalar_one()
        terminal = list(
            (
                await session.execute(
                    select(AuditLog).where(
                        AuditLog.org_id == artifact["org_id"],
                        AuditLog.resource_id == version["id"],
                        AuditLog.action.in_(["artifact.withdraw", "artifact.approve"]),
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(terminal) == 1
        if approval.status == "cancelled":
            assert first.status_code == 200 or second.status_code == 200
            assert actual_artifact.status == actual_version.state == "draft"
            assert actual_version.reviewed_by is None
            assert terminal[0].action == "artifact.withdraw"
            assert approval.request_payload["withdrawal"]["reason"] == "Concurrent synthetic withdrawal."
            if competitor == "review" and second.status_code == 200:
                assert (
                    approval.request_payload["review"]["notes"] == "Concurrent independent synthetic review."
                )
        else:
            assert competitor == "decision"
            assert approval.status == actual_artifact.status == actual_version.state == "approved"
            assert terminal[0].action == "artifact.approve"
        if competitor != "review":
            assert sorted([first.status_code, second.status_code]) in ([200, 404], [200, 409])
        else:
            assert first.status_code == 200 and second.status_code in {200, 409}


async def test_withdrawal_rolls_back_every_change_if_audit_fails(client, db, monkeypatch):
    from drillai.api.routers import engineering_products
    from drillai.db.models import ApprovalRequest, ArtifactVersion

    artifact, version, path, approval_id = await _submitted_program_for_transition_test(client)
    reviewed = await client.post(
        path + "/review",
        headers=headers("well_manager"),
        json={"notes": "Review retained after failed transaction."},
    )
    assert reviewed.status_code == 200
    original_audit = engineering_products._audit

    async def fail_audit(*args, **kwargs):
        if kwargs.get("action") == "artifact.withdraw":
            raise RuntimeError("injected audit storage failure")
        await original_audit(*args, **kwargs)

    monkeypatch.setattr(engineering_products, "_audit", fail_audit)
    with pytest.raises(RuntimeError, match="injected audit storage failure"):
        await client.post(
            path + "/withdraw",
            headers=headers("drilling_supervisor"),
            json={"reason": "Synthetic transaction rollback."},
        )
    async with db.session() as session:
        current_artifact = (
            await session.execute(select(Artifact).where(Artifact.id == artifact["id"]))
        ).scalar_one()
        current_version = (
            await session.execute(select(ArtifactVersion).where(ArtifactVersion.id == version["id"]))
        ).scalar_one()
        approval = (
            await session.execute(select(ApprovalRequest).where(ApprovalRequest.id == approval_id))
        ).scalar_one()
        assert current_artifact.status == current_version.state == "in_review"
        assert current_version.reviewed_by is not None
        assert approval.status == "pending"
        assert approval.request_payload["review"]["notes"] == "Review retained after failed transaction."
        assert "withdrawal" not in approval.request_payload
        audit = (
            (
                await session.execute(
                    select(AuditLog).where(
                        AuditLog.org_id == artifact["org_id"],
                        AuditLog.resource_id == version["id"],
                        AuditLog.action == "artifact.withdraw",
                    )
                )
            )
            .scalars()
            .all()
        )
        assert audit == []
    monkeypatch.setattr(engineering_products, "_audit", original_audit)
    retried = await client.post(
        path + "/withdraw",
        headers=headers("drilling_supervisor"),
        json={"reason": "Synthetic retry after rollback."},
    )
    assert retried.status_code == 200, retried.text


async def test_withdrawal_preserves_review_committed_after_approval_read(client, db, monkeypatch):
    """Force a SQLite race at a real read boundary; do not replace persistence or transition code."""
    from contextvars import ContextVar

    from drillai.db.models import ApprovalRequest
    from drillai.engineering.service import EngineeringProductService

    _artifact, _version, path, approval_id = await _submitted_program_for_transition_test(client)
    original = EngineeringProductService._pending_approval
    approval_read = asyncio.Event()
    review_committed = asyncio.Event()
    is_withdrawal = ContextVar("is_withdrawal", default=False)

    async def interleaved(self, version_id, *, for_update=False):
        approval = await original(self, version_id, for_update=for_update)
        if is_withdrawal.get():
            approval_read.set()
            await asyncio.wait_for(review_committed.wait(), timeout=10)
        return approval

    monkeypatch.setattr(EngineeringProductService, "_pending_approval", interleaved)

    async def withdraw_request():
        token = is_withdrawal.set(True)
        try:
            return await client.post(
                path + "/withdraw",
                headers=headers("drilling_supervisor"),
                json={"reason": "Race withdrawal."},
            )
        finally:
            is_withdrawal.reset(token)

    withdrawal = asyncio.create_task(withdraw_request())
    try:
        await asyncio.wait_for(approval_read.wait(), timeout=10)
        reviewed = await client.post(
            path + "/review",
            headers=headers("well_manager"),
            json={"notes": "Review committed during withdrawal."},
        )
        assert reviewed.status_code == 200, reviewed.text
    finally:
        review_committed.set()
    withdrawn = await withdrawal
    assert withdrawn.status_code == 409, withdrawn.text
    async with db.session() as session:
        approval = (
            await session.execute(select(ApprovalRequest).where(ApprovalRequest.id == approval_id))
        ).scalar_one()
        assert approval.status == "pending"
        assert approval.request_payload["review"]["notes"] == "Review committed during withdrawal."
        assert "withdrawal" not in approval.request_payload
    retried = await client.post(
        path + "/withdraw",
        headers=headers("drilling_supervisor"),
        json={"reason": "Retry after concurrent review."},
    )
    assert retried.status_code == 200, retried.text
    async with db.session() as session:
        approval = (
            await session.execute(select(ApprovalRequest).where(ApprovalRequest.id == approval_id))
        ).scalar_one()
        assert approval.status == "cancelled"
        assert approval.request_payload["review"]["notes"] == "Review committed during withdrawal."
        assert approval.request_payload["withdrawal"]["reason"] == "Retry after concurrent review."


@pytest.fixture
def isolated_program_postgres_url(postgres_url, tmp_path):
    """A separate disposable server prevents this create_all test contaminating migration tests."""
    import pgserver

    data_dir = tmp_path / "program-postgres"
    data_dir.mkdir()
    server = pgserver.get_server(str(data_dir))
    try:
        yield server.get_uri().replace("postgresql://", "postgresql+asyncpg://")
    finally:
        server.cleanup()


@pytest.mark.postgres
async def test_postgres_review_then_competing_withdrawal_preserves_history(
    isolated_program_postgres_url, monkeypatch
):
    """Exercise row locks with separate real HTTP transactions on PostgreSQL."""
    from contextvars import ContextVar

    import httpx

    from drillai.api.app import _warm_registries, create_app
    from drillai.core.config import Settings
    from drillai.db.models import ApprovalRequest
    from drillai.engineering.service import EngineeringProductService

    settings = Settings(
        _env_file=None,
        environment="test",
        auth_enabled=False,
        database_url=isolated_program_postgres_url,
        blob_backend="memory",
        scheduler_enabled=False,
    )
    app = create_app(settings)
    app.state.catalogues = _warm_registries()
    await app.state.database.create_all()
    reading = asyncio.Event()
    withdraw_attempted = asyncio.Event()
    release_review = asyncio.Event()
    is_review = ContextVar("pg_review", default=False)
    is_withdraw = ContextVar("pg_withdraw", default=False)
    original_pending = EngineeringProductService._pending_approval
    original_get = EngineeringProductService.get

    async def hold_review(self, version_id, *, for_update=False):
        approval = await original_pending(self, version_id, for_update=for_update)
        if is_review.get():
            reading.set()
            await asyncio.wait_for(release_review.wait(), timeout=15)
        return approval

    async def observe_withdraw(self, artifact_id, *, for_update=False):
        if is_withdraw.get():
            withdraw_attempted.set()
        return await original_get(self, artifact_id, for_update=for_update)

    async def scoped_post(http, context, url, **kwargs):
        token = context.set(True)
        try:
            return await http.post(url, **kwargs)
        finally:
            context.reset(token)

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
            _artifact, _version, path, approval_id = await _submitted_program_for_transition_test(http)
            monkeypatch.setattr(EngineeringProductService, "_pending_approval", hold_review)
            monkeypatch.setattr(EngineeringProductService, "get", observe_withdraw)
            review_task = asyncio.create_task(
                scoped_post(
                    http,
                    is_review,
                    path + "/review",
                    headers=headers("well_manager"),
                    json={"notes": "PostgreSQL concurrent review."},
                )
            )
            withdraw_task = None
            try:
                await asyncio.wait_for(reading.wait(), timeout=15)
                withdraw_task = asyncio.create_task(
                    scoped_post(
                        http,
                        is_withdraw,
                        path + "/withdraw",
                        headers=headers("drilling_supervisor"),
                        json={"reason": "PostgreSQL concurrent withdrawal."},
                    )
                )
                await asyncio.wait_for(withdraw_attempted.wait(), timeout=15)
            finally:
                release_review.set()
            review_response = await review_task
            assert review_response.status_code == 200, review_response.text
            assert withdraw_task is not None
            withdrawal = await withdraw_task
            assert withdrawal.status_code == 200, withdrawal.text
            async with app.state.database.session() as session:
                approval = (
                    await session.execute(select(ApprovalRequest).where(ApprovalRequest.id == approval_id))
                ).scalar_one()
                assert approval.status == "cancelled"
                assert approval.request_payload["review"]["notes"] == "PostgreSQL concurrent review."
                assert approval.request_payload["withdrawal"]["reason"] == "PostgreSQL concurrent withdrawal."
    finally:
        release_review.set()
        await app.state.database.dispose()


async def test_unlinked_procedure_is_a_draft_but_cannot_enter_review(client, db):
    project, well, bore, _ = await _create_well(client, name="Unlinked procedure")
    created = await client.post(
        f"/api/v1/wells/{well}/engineering-products",
        headers=headers("engineer"),
        json={
            "kind": "procedure",
            "title": "Unlinked synthetic draft",
            "project_id": project,
            "wellbore_id": bore,
            "payload": _procedure_payload(),
        },
    )
    assert created.status_code == 201, created.text
    artifact, version = created.json()["artifact"], created.json()["version"]
    path = f"/api/v1/engineering-products/{artifact['id']}/versions/{version['id']}"
    validated = await client.post(f"{path}/validate", headers=headers("engineer"))
    assert validated.status_code == 200, validated.text
    assert validated.json()["validation"]["state"] == "blocked"
    assert any(
        f["code"] == "linked_program_revision_required" for f in validated.json()["validation"]["findings"]
    )
    submitted = await client.post(f"{path}/submit", headers=headers("drilling_supervisor"))
    assert submitted.status_code == 422, submitted.text
    async with db.session() as session:
        stored = (await session.execute(select(Artifact).where(Artifact.id == artifact["id"]))).scalar_one()
        assert stored.status == "draft"


async def test_procedure_program_link_rejects_other_wellbore_and_preserves_same_bore(client):
    project, well, bore, section = await _create_well(client, name="Program bore isolation")
    created = await client.post(
        f"/api/v1/wells/{well}/engineering-products",
        headers=headers("engineer"),
        json={
            "kind": "program",
            "title": "Bore-specific program",
            "project_id": project,
            "wellbore_id": bore,
            "payload": _program_payload(section),
        },
    )
    assert created.status_code == 201, created.text
    program = created.json()
    await _approve(client, program["artifact"]["id"], program["version"]["id"])
    second = await client.post(
        f"/api/v1/wells/{well}/wellbores",
        headers=headers("well_manager"),
        json={"name": "Other bore", "purpose": "sidetrack", "parent_wellbore_id": bore},
    )
    assert second.status_code == 201, second.text
    body = {
        "kind": "procedure",
        "title": "Synthetic controlled procedure",
        "project_id": project,
        "payload": _procedure_payload(),
        "linked_program_version_id": program["version"]["id"],
    }
    wrong = await client.post(
        f"/api/v1/wells/{well}/engineering-products",
        headers=headers("engineer"),
        json={**body, "wellbore_id": second.json()["id"]},
    )
    assert wrong.status_code == 422, wrong.text
    no_bore = await client.post(
        f"/api/v1/wells/{well}/engineering-products", headers=headers("engineer"), json=body
    )
    assert no_bore.status_code == 422, no_bore.text
    correct = await client.post(
        f"/api/v1/wells/{well}/engineering-products",
        headers=headers("engineer"),
        json={**body, "wellbore_id": bore},
    )
    assert correct.status_code == 201, correct.text
    await _approve(client, correct.json()["artifact"]["id"], correct.json()["version"]["id"])


async def test_legacy_scope_mismatch_invalidates_link_readback_and_stale_validation(client, db):
    project, well, bore, section = await _create_well(client, name="Legacy link revalidation")
    created = await client.post(
        f"/api/v1/wells/{well}/engineering-products",
        headers=headers("engineer"),
        json={
            "kind": "program",
            "title": "Legacy scoped program",
            "project_id": project,
            "wellbore_id": bore,
            "payload": _program_payload(section),
        },
    )
    assert created.status_code == 201, created.text
    program = created.json()
    await _approve(client, program["artifact"]["id"], program["version"]["id"])
    procedure = await client.post(
        f"/api/v1/wells/{well}/engineering-products",
        headers=headers("engineer"),
        json={
            "kind": "procedure",
            "title": "Legacy scoped procedure",
            "project_id": project,
            "wellbore_id": bore,
            "payload": _procedure_payload(),
            "linked_program_version_id": program["version"]["id"],
        },
    )
    assert procedure.status_code == 201, procedure.text
    artifact, version = procedure.json()["artifact"], procedure.json()["version"]
    path = f"/api/v1/engineering-products/{artifact['id']}/versions/{version['id']}"
    valid = await client.post(f"{path}/validate", headers=headers("engineer"))
    assert valid.status_code == 200 and valid.json()["validation"]["state"] in {"passed", "warnings"}
    # Simulate a legacy, already-persisted mismatched link; the new authoring path rejects it.
    second = await client.post(
        f"/api/v1/wells/{well}/wellbores",
        headers=headers("well_manager"),
        json={"name": "Legacy other bore", "purpose": "sidetrack", "parent_wellbore_id": bore},
    )
    assert second.status_code == 201, second.text
    async with db.session() as session:
        persisted = (
            await session.execute(select(Artifact).where(Artifact.id == artifact["id"]))
        ).scalar_one()
        persisted.wellbore_id = second.json()["id"]
        await session.commit()
    readback = await client.get(f"/api/v1/engineering-products/{artifact['id']}", headers=headers("engineer"))
    assert readback.status_code == 200 and readback.json()["linked_program_current_state"] == "scope_mismatch"
    exported = await client.get(f"{path}/exports/json", headers=headers("engineer"))
    # Missing or cross-scope program links must not produce a controlled procedure export.
    assert exported.status_code == 409, exported.text
    detail = await client.get(path, headers=headers("engineer"))
    assert (
        detail.status_code == 200
        and detail.json()["linked_program"]["version_id"] == program["version"]["id"]
    )
    revision = await client.post(
        f"/api/v1/engineering-products/{artifact['id']}/versions",
        headers=headers("engineer"),
        json={
            "expected_current_version": 1,
            "change_reason": "Legacy mismatch test",
            "payload": _procedure_payload(),
        },
    )
    assert revision.status_code == 422, revision.text
    submit = await client.post(f"{path}/submit", headers=headers("drilling_supervisor"))
    assert submit.status_code == 409, submit.text
    validated = await client.post(f"{path}/validate", headers=headers("engineer"))
    assert validated.status_code == 200 and validated.json()["validation"]["state"] == "blocked"
    assert any(
        f["code"] == "linked_program_revision_not_currently_approved"
        for f in validated.json()["validation"]["findings"]
    )


async def test_program_scope_coverage_direction_including_section_and_operation():
    from types import SimpleNamespace

    from drillai.documents.scope import DocumentScope
    from drillai.engineering.service import EngineeringProductService

    dimensions = ("project_id", "well_id", "wellbore_id", "section_id", "operation_id")
    full = {field: f"{field}-a" for field in dimensions}
    scope = DocumentScope(**full)
    for field in dimensions:
        wider = {**full, field: None}
        assert EngineeringProductService._program_scope_applies(SimpleNamespace(**wider), scope)
        assert not EngineeringProductService._program_scope_applies(
            SimpleNamespace(**full),
            DocumentScope(**wider),
        )
        assert not EngineeringProductService._program_scope_applies(
            SimpleNamespace(**{**full, field: f"{field}-other"}),
            scope,
        )
    assert EngineeringProductService._program_scope_applies(SimpleNamespace(**full), scope)


async def test_program_rejects_changed_engine_payload_with_unchanged_stored_hash(client, db):
    """Persisted engine hashes must be checked against the actual input/output, not trusted labels."""
    from drillai.db.models import EngineRun

    project, well, bore, section = await _create_well(client, name="Engine provenance integrity")
    for field in ("inputs", "outputs"):
        run_response = await client.post(
            "/api/v1/registry/engines/drilling.mse/run",
            headers=headers("engineer"),
            json={
                "project_id": project,
                "well_id": well,
                "wellbore_id": bore,
                "inputs": {
                    "wob_si": 100000,
                    "torque_si": 2650,
                    "rpm_si": 96,
                    "rop_si": 18,
                    "bit_diameter_si": 0.2032,
                },
            },
        )
        assert run_response.status_code == 200, run_response.text
        run_id = run_response.json()["engine_run_id"]
        payload = _program_payload(section)
        payload["design_basis"][0]["source_references"] = [{"kind": "engine_run", "id": run_id}]
        created = await client.post(
            f"/api/v1/wells/{well}/engineering-products",
            headers=headers("engineer"),
            json={
                "kind": "program",
                "title": f"Program with {field} evidence",
                "project_id": project,
                "wellbore_id": bore,
                "payload": payload,
            },
        )
        assert created.status_code == 201, created.text
        artifact, version = created.json()["artifact"], created.json()["version"]
        path = f"/api/v1/engineering-products/{artifact['id']}/versions/{version['id']}"
        validation = await client.post(f"{path}/validate", headers=headers("engineer"))
        assert validation.status_code == 200, validation.text
        assert validation.json()["validation"]["state"] in {"passed", "warnings"}
        async with db.session() as session:
            row = (await session.execute(select(EngineRun).where(EngineRun.id == run_id))).scalar_one()
            setattr(row, field, {**getattr(row, field), "tampered": True})
            await session.commit()
        submitted = await client.post(f"{path}/submit", headers=headers("drilling_supervisor"))
        assert submitted.status_code in {409, 422}, submitted.text
        exported = await client.get(f"{path}/exports/json", headers=headers("engineer"))
        assert exported.status_code in {409, 422}, exported.text
        created_again = await client.post(
            f"/api/v1/wells/{well}/engineering-products",
            headers=headers("engineer"),
            json={
                "kind": "program",
                "title": f"Reject corrupted {field}",
                "project_id": project,
                "wellbore_id": bore,
                "payload": payload,
            },
        )
        assert created_again.status_code in {409, 422}, created_again.text


async def test_generate_single_section_capacity_draft_uses_persisted_engine_result(client, db):
    import math

    from drillai.db.models import EngineRun

    project, well, bore, section = await _create_well(client, name="Generated capacity draft")
    body = {
        "title": "Synthetic calculated draft",
        "code": "SYN-CAPACITY",
        "project_id": project,
        "wellbore_id": bore,
        "payload": _program_payload(section),
        "string_od_m": 0.127,
        "string_id_m": 0.1,
    }
    endpoint = f"/api/v1/wells/{well}/engineering-products/generate-capacity-draft"
    request_headers = headers("engineer", **{"Idempotency-Key": "synthetic-generated-capacity"})
    response = await client.post(endpoint, json=body, headers=request_headers)
    assert response.status_code == 201, response.text
    data = response.json()
    replay = await client.post(endpoint, json=body, headers=request_headers)
    assert replay.status_code == 201 and replay.json() == data
    conflict = await client.post(endpoint, json={**body, "string_od_m": 0.13}, headers=request_headers)
    assert conflict.status_code == 409, conflict.text
    assert data["artifact"]["status"] == "draft"
    assert data["artifact"]["code"] == "SYN-CAPACITY"
    run_id = data["calculation"]["engine_run_id"]
    assert data["version"]["engine_run_ids"] == [run_id]
    async with db.session() as session:
        run = (await session.execute(select(EngineRun).where(EngineRun.id == run_id))).scalar_one()
        assert run.engine_key == "wellbore.capacity" and run.wellbore_id == bore
        # Independent cylindrical annulus volume, SI. Not independent field qualification.
        assert run.outputs["annulus_volume_si"] == pytest.approx(math.pi / 4 * (0.2159**2 - 0.127**2) * 2000)
    path = f"/api/v1/engineering-products/{data['artifact']['id']}/versions/{data['version']['id']}"
    validated = await client.post(path + "/validate", headers=headers("engineer"))
    assert validated.status_code == 200, validated.text
    assert validated.json()["validation"]["field_acceptance"] == "not_established"
    missing = _program_payload(section)
    missing["sections"][0]["hole_diameter"] = {
        "state": "unknown",
        "dimension": "length",
        "reason": "Not supplied",
    }
    rejected = await client.post(endpoint, json={**body, "payload": missing}, headers=headers("engineer"))
    assert rejected.status_code == 422, rejected.text
    invalid_geometry = await client.post(
        endpoint, json={**body, "string_id_m": 0.13}, headers=headers("engineer")
    )
    assert invalid_geometry.status_code == 422, invalid_geometry.text
    other_project, other_well, other_bore, other_section = await _create_well(client, name="Other scope")
    out_of_scope = _program_payload(other_section)
    wrong = await client.post(endpoint, json={**body, "payload": out_of_scope}, headers=headers("engineer"))
    assert wrong.status_code in {404, 422}, wrong.text
    assert other_project != project and other_well != well and other_bore != bore
    async with db.session() as session:
        rows = (await session.execute(select(EngineRun).where(EngineRun.id == run_id))).scalars().all()
        assert len(rows) == 1


async def test_program_binds_engine_input_digest_and_assumptions_even_if_labels_change(client, db):
    from drillai.core.serialization import content_hash
    from drillai.db.models import EngineRun

    project, well, bore, section = await _create_well(client, name="Engine basis snapshot")
    for field in ("inputs", "assumptions"):
        run = await client.post(
            "/api/v1/registry/engines/drilling.mse/run",
            headers=headers("engineer"),
            json={
                "project_id": project,
                "well_id": well,
                "wellbore_id": bore,
                "inputs": {
                    "wob_si": 100000,
                    "torque_si": 2650,
                    "rpm_si": 96,
                    "rop_si": 18,
                    "bit_diameter_si": 0.2032,
                },
            },
        )
        assert run.status_code == 200, run.text
        run_id = run.json()["engine_run_id"]
        payload = _program_payload(section)
        payload["design_basis"][0]["source_references"] = [{"kind": "engine_run", "id": run_id}]
        created = await client.post(
            f"/api/v1/wells/{well}/engineering-products",
            headers=headers("engineer"),
            json={
                "kind": "program",
                "title": "Bound engine basis",
                "project_id": project,
                "wellbore_id": bore,
                "payload": payload,
            },
        )
        assert created.status_code == 201, created.text
        artifact, version = created.json()["artifact"], created.json()["version"]
        path = f"/api/v1/engineering-products/{artifact['id']}/versions/{version['id']}"
        async with db.session() as session:
            row = (await session.execute(select(EngineRun).where(EngineRun.id == run_id))).scalar_one()
            if field == "inputs":
                row.inputs = {**row.inputs, "wob_si": 12345}
                row.inputs_hash = content_hash(row.inputs)
            else:
                row.assumptions = [*(row.assumptions or []), "changed after authoring"]
            await session.commit()
        validation = await client.post(f"{path}/validate", headers=headers("engineer"))
        assert validation.status_code == 409, validation.text
        exported = await client.get(f"{path}/exports/json", headers=headers("engineer"))
        assert exported.status_code == 409, exported.text


async def test_legacy_engine_lineage_remains_readable_and_revision_upgrades_basis(client, db):
    from drillai.db.models import ArtifactVersion
    from drillai.engineering.service import EngineeringProductService

    project, well, bore, section = await _create_well(client, name="Legacy engine lineage")
    run = await client.post(
        "/api/v1/registry/engines/drilling.mse/run",
        headers=headers("engineer"),
        json={
            "project_id": project,
            "well_id": well,
            "wellbore_id": bore,
            "inputs": {
                "wob_si": 100000,
                "torque_si": 2650,
                "rpm_si": 96,
                "rop_si": 18,
                "bit_diameter_si": 0.2032,
            },
        },
    )
    assert run.status_code == 200, run.text
    payload = _program_payload(section)
    payload["design_basis"][0]["source_references"] = [
        {"kind": "engine_run", "id": run.json()["engine_run_id"]}
    ]
    created = await client.post(
        f"/api/v1/wells/{well}/engineering-products",
        headers=headers("engineer"),
        json={
            "kind": "program",
            "title": "Legacy basis",
            "project_id": project,
            "wellbore_id": bore,
            "payload": payload,
        },
    )
    assert created.status_code == 201, created.text
    artifact, version = created.json()["artifact"], created.json()["version"]
    async with db.session() as session:
        row = (
            await session.execute(select(ArtifactVersion).where(ArtifactVersion.id == version["id"]))
        ).scalar_one()
        summary = dict(row.validation_summary)
        lineage = [dict(item) for item in summary["source_lineage"]]
        lineage[0].pop("record_fingerprint")
        summary["source_lineage"] = lineage
        row.validation_summary = summary
        row.content_hash = EngineeringProductService._content_hash(
            schema_key=row.schema_key,
            schema_version=row.schema_version,
            payload=row.payload,
            source_lineage=lineage,
            linked_program=summary.get("linked_program"),
        )
        await session.commit()
    path = f"/api/v1/engineering-products/{artifact['id']}/versions/{version['id']}"
    export = await client.get(path + "/exports/json", headers=headers("engineer"))
    assert export.status_code == 200, export.text
    validation = await client.post(path + "/validate", headers=headers("engineer"))
    assert (
        validation.status_code == 200
        and validation.json()["validation"]["ruleset"] == "drillai.program-structure.v5"
    )
    revision = await client.post(
        f"/api/v1/engineering-products/{artifact['id']}/versions",
        headers=headers("engineer"),
        json={"expected_current_version": 1, "change_reason": "Upgrade legacy basis", "payload": payload},
    )
    assert revision.status_code == 201, revision.text
    assert revision.json()["version"]["validation_summary"]["source_lineage"][0]["record_fingerprint"]


async def test_capacity_generator_models_two_declared_sections_with_persisted_lineage(client, db):
    import copy
    import math

    from drillai.db.models import EngineRun

    project, well, bore, section = await _create_well(client, name="Multi-section capacity scenario")
    second = await client.post(
        f"/api/v1/wellbores/{bore}/sections",
        headers=headers("well_manager"),
        json={"sequence": 2, "name": "Synthetic lower section"},
    )
    assert second.status_code == 201, second.text
    payload = _program_payload(section)
    payload["sections"][0]["planned_md_to"] = _quantity(1000, "m")
    lower = copy.deepcopy(payload["sections"][0])
    lower.update(
        sequence=2,
        name="Synthetic lower section",
        section_id=second.json()["id"],
        hole_diameter=_quantity(0.19, "m"),
        planned_md_from=_quantity(1000, "m"),
        planned_md_to=_quantity(2000, "m"),
    )
    payload["sections"].append(lower)
    body = {
        "title": "Synthetic multi-section scenario",
        "project_id": project,
        "wellbore_id": bore,
        "payload": payload,
        "string_od_m": 0.127,
        "string_id_m": 0.1,
    }
    path = f"/api/v1/wells/{well}/engineering-products/generate-capacity-draft"
    h = headers("engineer", **{"Idempotency-Key": "multi-section-scenario"})
    response = await client.post(path, headers=h, json=body)
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["artifact"]["section_id"] is None
    assert data["artifact"]["wellbore_id"] == bore
    assert (await client.post(path, headers=h, json=body)).json() == data
    run_id = data["calculation"]["engine_run_id"]
    assert data["version"]["engine_run_ids"] == [run_id]
    expected = math.pi / 4 * ((0.2159**2 - 0.127**2) * 1000 + (0.19**2 - 0.127**2) * 1000)
    assert data["calculation"]["result"]["annulus_volume_si"] == pytest.approx(expected)
    assert len(data["calculation"]["result"]["intervals"]) == 2
    async with db.session() as session:
        run = (await session.execute(select(EngineRun).where(EngineRun.id == run_id))).scalar_one()
        assert run.wellbore_id == bore and run.section_id is None
        assert len(run.inputs["elements"]) == 3
    read_path = f"/api/v1/engineering-products/{data['artifact']['id']}/versions/{data['version']['id']}/capacity-scenarios"
    read = await client.get(read_path, headers=headers("engineer"))
    assert read.status_code == 200, read.text
    assert read.json()["items"][0]["geometry_matches_revision"] is True
    assert read.json()["items"][0]["run"]["id"] == run_id
    basis = data["version"]["payload"]["design_basis"][-1]
    assert basis["basis"] == "assumption"
    assert basis["source_references"][0]["id"] == run_id
    assert "casing" in " ".join(data["limitations"]).lower()
    validation = await client.post(
        f"/api/v1/engineering-products/{data['artifact']['id']}/versions/{data['version']['id']}/validate",
        headers=headers("engineer"),
    )
    assert validation.status_code == 200, validation.text
    assert validation.json()["validation"]["field_acceptance"] == "not_established"
    async with db.session() as session:
        changed = (await session.execute(select(EngineRun).where(EngineRun.id == run_id))).scalar_one()
        changed.input_source_id = "0" * 64
        await session.commit()
    assert (await client.get(read_path, headers=headers("engineer"))).status_code == 409
    assert (
        await client.post(
            f"/api/v1/engineering-products/{data['artifact']['id']}/versions/{data['version']['id']}/validate",
            headers=headers("engineer"),
        )
    ).status_code == 409


async def test_capacity_generator_rejects_gaps_overlaps_duplicate_and_foreign_sections(client):
    import copy

    project, well, bore, section = await _create_well(client, name="Multi-section validation")
    second = await client.post(
        f"/api/v1/wellbores/{bore}/sections",
        headers=headers("well_manager"),
        json={"sequence": 2, "name": "Synthetic lower section"},
    )
    assert second.status_code == 201, second.text
    _, _, _, foreign = await _create_well(client, name="Foreign section")
    payload = _program_payload(section)
    payload["sections"][0]["planned_md_to"] = _quantity(1000, "m")
    lower = copy.deepcopy(payload["sections"][0])
    lower.update(
        sequence=2,
        name="Lower section",
        section_id=second.json()["id"],
        planned_md_from=_quantity(1000, "m"),
        planned_md_to=_quantity(2000, "m"),
    )
    payload["sections"].append(lower)
    endpoint = f"/api/v1/wells/{well}/engineering-products/generate-capacity-draft"
    for change in ("gap", "overlap", "duplicate", "foreign", "unknown"):
        candidate = copy.deepcopy(payload)
        row = candidate["sections"][1]
        if change == "gap":
            row["planned_md_from"] = _quantity(1100, "m")
        if change == "overlap":
            row["planned_md_from"] = _quantity(900, "m")
        if change == "duplicate":
            row["section_id"] = section
        if change == "foreign":
            row["section_id"] = foreign
        if change == "unknown":
            row["hole_diameter"] = {"state": "unknown", "dimension": "length", "reason": "Not supplied"}
        response = await client.post(
            endpoint,
            headers=headers("engineer"),
            json={
                "title": "Reject invalid scenario",
                "project_id": project,
                "wellbore_id": bore,
                "payload": candidate,
                "string_od_m": 0.127,
                "string_id_m": 0.1,
            },
        )
        assert response.status_code in {404, 422}, (change, response.text)
    products = await client.get(f"/api/v1/wells/{well}/engineering-products", headers=headers("engineer"))
    assert products.status_code == 200
    assert products.json()["total"] == 0


async def test_generated_capacity_revision_with_changed_geometry_cannot_reuse_old_result(client, db):
    import copy
    from types import SimpleNamespace

    from drillai.core.serialization import content_hash
    from drillai.db.models import EngineRun
    from drillai.engineering.service import EngineeringProductService

    project, well, bore, section = await _create_well(client, name="Stale capacity geometry")
    payload = _program_payload(section)
    generated = await client.post(
        f"/api/v1/wells/{well}/engineering-products/generate-capacity-draft",
        headers=headers("engineer"),
        json={
            "title": "Synthetic capacity basis",
            "project_id": project,
            "wellbore_id": bore,
            "payload": payload,
            "string_od_m": 0.127,
            "string_id_m": 0.1,
        },
    )
    assert generated.status_code == 201, generated.text
    artifact, version = generated.json()["artifact"], generated.json()["version"]
    async with db.session() as session:
        saved = (
            await session.execute(select(EngineRun).where(EngineRun.id == version["engine_run_ids"][0]))
        ).scalar_one()
        legacy = copy.copy(saved)
        legacy.input_source_id = None
        legacy.inputs = copy.deepcopy(saved.inputs)
        legacy.inputs["elements"][0].pop("name")  # Mission 22 intervals predate named holes.
        old_fingerprint = content_hash(
            {
                key: getattr(legacy, key)
                for key in (
                    "engine_key",
                    "engine_version",
                    "inputs_hash",
                    "outputs_hash",
                    "units",
                    "assumptions",
                    "limitations",
                    "status",
                    "is_feasible",
                    "constraint_violations",
                    "warnings",
                )
            }
        )
        assert EngineeringProductService._engine_record_fingerprint(legacy) == old_fingerprint
        assert EngineeringProductService._capacity_scenario_matches_revision(
            SimpleNamespace(section_id=section), SimpleNamespace(payload=version["payload"]), legacy
        )
    manual_basis = {
        "topic": "single_section_capacity_scenario",
        "statement": "Engineer note, not a generated result.",
        "basis": "unknown",
        "reason": "A manual note must not be discarded.",
    }
    payload["design_basis"].append(manual_basis)
    payload["design_basis"].append(version["payload"]["design_basis"][-1])
    payload["sections"][0]["hole_diameter"] = _quantity(0.2, "m")
    revised = await client.post(
        f"/api/v1/engineering-products/{artifact['id']}/versions",
        headers=headers("engineer"),
        json={
            "expected_current_version": 1,
            "change_reason": "Changed declared hole diameter",
            "payload": payload,
        },
    )
    assert revised.status_code == 201, revised.text
    version_id = revised.json()["version"]["id"]
    path = f"/api/v1/engineering-products/{artifact['id']}/versions/{version_id}"
    read = await client.get(path + "/capacity-scenarios", headers=headers("engineer"))
    assert read.status_code == 200, read.text
    assert read.json()["items"][0]["geometry_matches_revision"] is False
    validated = await client.post(path + "/validate", headers=headers("engineer"))
    assert validated.status_code == 200, validated.text
    assert validated.json()["validation"]["state"] == "blocked"
    assert any(
        item["code"] == "capacity_scenario_geometry_stale"
        for item in validated.json()["validation"]["findings"]
    )
    exported = await client.get(path + "/exports/json", headers=headers("engineer"))
    assert exported.status_code == 409, exported.text
    submission = await client.post(path + "/submit", headers=headers("drilling_supervisor"))
    assert submission.status_code in {409, 422}, submission.text
    revise_path = f"/api/v1/engineering-products/{artifact['id']}/versions"
    recalc_body = {
        "expected_current_version": 2,
        "change_reason": "Recalculate changed geometry",
        "payload": payload,
        "capacity_scenario": {"string_od_m": 0.127, "string_id_m": 0.1},
    }
    conflict = await client.post(
        revise_path, headers=headers("engineer"), json={**recalc_body, "expected_current_version": 1}
    )
    assert conflict.status_code == 409, conflict.text
    async with db.session() as session:
        runs = (await session.execute(select(EngineRun.id).where(EngineRun.well_id == well))).scalars().all()
        assert runs == version["engine_run_ids"]  # failed compare-and-swap did not persist its calculation
    replay_headers = headers("engineer", **{"Idempotency-Key": "recalculate-capacity"})
    recalculated = await client.post(revise_path, headers=replay_headers, json=recalc_body)
    assert recalculated.status_code == 201, recalculated.text
    assert (
        await client.post(revise_path, headers=replay_headers, json=recalc_body)
    ).json() == recalculated.json()
    refreshed = recalculated.json()["version"]
    assert any(
        item["statement"] == manual_basis["statement"] for item in refreshed["payload"]["design_basis"]
    )
    assert len(refreshed["engine_run_ids"]) == 1
    assert refreshed["engine_run_ids"][0] != version["engine_run_ids"][0]
    refreshed_path = f"/api/v1/engineering-products/{artifact['id']}/versions/{refreshed['id']}"
    check = await client.get(refreshed_path + "/capacity-scenarios", headers=headers("engineer"))
    assert check.status_code == 200 and check.json()["items"][0]["geometry_matches_revision"] is True
    checked = await client.post(refreshed_path + "/validate", headers=headers("engineer"))
    assert checked.status_code == 200, checked.text
    assert checked.json()["validation"]["state"] in {"passed", "warnings"}
    assert (
        await client.get(refreshed_path + "/exports/json", headers=headers("engineer"))
    ).status_code == 200
    # Equivalent physical dimension entered in a different unit is a changed author-time basis.
    payload["design_basis"][-1] = refreshed["payload"]["design_basis"][-1]
    payload["sections"][0]["hole_diameter"] = _quantity(200, "mm")
    unit_revision = await client.post(
        f"/api/v1/engineering-products/{artifact['id']}/versions",
        headers=headers("engineer"),
        json={"expected_current_version": 3, "change_reason": "Change the declared unit", "payload": payload},
    )
    assert unit_revision.status_code == 201, unit_revision.text
    unit_path = (
        f"/api/v1/engineering-products/{artifact['id']}/versions/{unit_revision.json()['version']['id']}"
    )
    unit_check = await client.post(unit_path + "/validate", headers=headers("engineer"))
    assert unit_check.status_code == 200, unit_check.text
    assert unit_check.json()["validation"]["state"] == "blocked"
    assert any(
        item["code"] == "capacity_scenario_geometry_stale"
        for item in unit_check.json()["validation"]["findings"]
    )
    payload["sections"][0]["hole_diameter"] = _quantity(0.2, "m")
    payload["design_basis"][-1]["statement"] = "Fabricated capacity result"
    altered = await client.post(
        revise_path,
        headers=headers("engineer"),
        json={"expected_current_version": 4, "change_reason": "Change generated summary", "payload": payload},
    )
    assert altered.status_code == 201, altered.text
    altered_path = f"/api/v1/engineering-products/{artifact['id']}/versions/{altered.json()['version']['id']}"
    altered_validation = await client.post(altered_path + "/validate", headers=headers("engineer"))
    assert altered_validation.status_code == 200, altered_validation.text
    assert altered_validation.json()["validation"]["state"] == "blocked"
    assert (await client.get(altered_path + "/exports/json", headers=headers("engineer"))).status_code == 409


async def test_well_design_program_links_sections_and_trajectory_and_refreshes_safely(client):
    import copy

    project, well, bore, section = await _create_well(client, name="Synthetic design integration")
    update = await client.patch(
        f"/api/v1/wellbores/{bore}/sections/{section}",
        headers=headers("well_manager"),
        json={
            "hole_diameter_si": 0.216,
            "planned_top_md_si": 0.0,
            "planned_bottom_md_si": 1000.0,
            "casing_od_si": 0.178,
            "casing_shoe_md_si": 980.0,
            "casing_grade": "Synthetic grade",
            "pore_pressure_gradient_si": 9500.0,
            "pressure_source": "Synthetic declared estimate",
        },
    )
    assert update.status_code == 200, update.text
    lower = await client.post(
        f"/api/v1/wellbores/{bore}/sections",
        headers=headers("well_manager"),
        json={
            "sequence": 2,
            "name": "Lower planned section",
            "hole_diameter_si": 0.156,
            "planned_top_md_si": 1000.0,
            "planned_bottom_md_si": 2000.0,
        },
    )
    assert lower.status_code == 201, lower.text
    survey_body = {
        "wellbore_id": bore,
        "name": "Synthetic planned path",
        "kind": "plan",
        "expected_current_version": 0,
        "reason": "Synthetic plan",
        "datum": "rkb",
        "stations": [
            {
                "md_value": md,
                "md_unit": "m",
                "inclination_value": 0,
                "azimuth_value": 0,
                "azimuth_reference": "true",
                "azimuth_reference_id": "synthetic-true",
                "source": "plan",
            }
            for md in (0, 100)
        ],
    }
    survey = await client.post(f"/api/v1/wells/{well}/surveys", headers=headers("engineer"), json=survey_body)
    assert survey.status_code == 201, survey.text
    trajectory = survey.json()["trajectory"]
    body = {
        "title": "Synthetic source-linked design",
        "project_id": project,
        "wellbore_id": bore,
        "trajectory_id": trajectory["id"],
    }
    path = f"/api/v1/wells/{well}/engineering-products/generate-well-design-draft"
    h = headers("engineer", **{"Idempotency-Key": "well-design-generated"})
    result = await client.post(path, headers=h, json=body)
    assert result.status_code == 201, result.text
    assert (await client.post(path, headers=h, json=body)).json() == result.json()
    artifact, version = result.json()["artifact"], result.json()["version"]
    assert [x["section_id"] for x in version["payload"]["sections"]] == [section, lower.json()["id"]]
    assert version["payload"]["sections"][0]["hole_diameter"]["source_kind"] == "well_section"
    detail = version["payload"]["design_snapshot"]["section_details"][0]
    assert detail["casing_od_si"] == 0.178 and detail["pore_pressure_gradient_si"] == 9500.0
    basis = next(
        x for x in version["payload"]["design_basis"] if x["topic"] == f"well_section_design:{section}"
    )
    assert (
        "casing OD: 0.178 m" in basis["statement"]
        and "pore-pressure gradient: 9500.0 Pa/m" in basis["statement"]
    )
    assert trajectory["engine_run_id"] in version["engine_run_ids"]
    version_path = f"/api/v1/engineering-products/{artifact['id']}/versions/{version['id']}"
    stripped = copy.deepcopy(version["payload"])
    stripped["design_snapshot"] = None
    for section_row in stripped["sections"]:
        for key in (
            "hole_diameter",
            "planned_md_from",
            "planned_md_to",
            "mud_density_min",
            "mud_density_max",
        ):
            value = section_row.get(key)
            if isinstance(value, dict) and value.get("source_kind") == "well_section":
                value["source_kind"] = "operator_entered"
                value["source_ref"] = None
    rejected = await client.post(
        f"/api/v1/engineering-products/{artifact['id']}/versions",
        headers=headers("engineer"),
        json={
            "expected_current_version": 1,
            "payload": stripped,
            "change_reason": "Attempt to discard provenance",
        },
    )
    assert rejected.status_code in (409, 422), rejected.text
    assert (await client.get(version_path, headers=headers("engineer"))).json()["well_design_current"] is True
    validation = await client.post(version_path + "/validate", headers=headers("engineer"))
    assert validation.status_code == 200, validation.text
    assert any(x["code"] == "program_objectives_missing" for x in validation.json()["validation"]["findings"])
    assert any(
        x["code"] == "well_design_evidence_incomplete" for x in validation.json()["validation"]["findings"]
    )
    assert not any(
        x["code"] == "well_design_snapshot_stale" for x in validation.json()["validation"]["findings"]
    )
    changed = await client.patch(
        f"/api/v1/wellbores/{bore}/sections/{section}",
        headers=headers("well_manager"),
        json={"hole_diameter_si": 0.22},
    )
    assert changed.status_code == 200, changed.text
    assert (await client.get(version_path, headers=headers("engineer"))).json()[
        "well_design_current"
    ] is False
    stale = await client.post(version_path + "/validate", headers=headers("engineer"))
    assert stale.status_code == 200, stale.text
    assert any(x["code"] == "well_design_snapshot_stale" for x in stale.json()["validation"]["findings"])
    assert (await client.get(version_path + "/exports/json", headers=headers("engineer"))).status_code == 409
    survey_revision = {
        **survey_body,
        "expected_current_version": 1,
        "base_trajectory_id": trajectory["id"],
        "reason": "Synthetic revision",
        "stations": copy.deepcopy(survey_body["stations"]),
    }
    survey_revision["stations"][1]["md_value"] = 101
    next_survey = await client.post(
        f"/api/v1/wells/{well}/surveys", headers=headers("engineer"), json=survey_revision
    )
    assert next_survey.status_code == 201, next_survey.text

    def editable(value):
        if isinstance(value, list):
            return [editable(item) for item in value]
        if isinstance(value, dict):
            return {
                key: editable(item)
                for key, item in value.items()
                if key not in {"value_si", "canonical_unit", "entered_by", "entered_at"}
            }
        return value

    revised_payload = editable(version["payload"])
    # Retain incompatible observations: a refresh must not silently select master data.
    conflicted_payload = copy.deepcopy(revised_payload)
    conflicted_payload["sections"][0]["hole_diameter"] = {
        "state": "conflicting",
        "dimension": "length",
        "reason": "Synthetic conflicting sources",
        "observations": [
            {"value": 0.216, "unit": "m", "source_kind": "operator_entered"},
            {"value": 0.217, "unit": "m", "source_kind": "operator_entered"},
        ],
    }
    conflict = await client.post(
        f"/api/v1/engineering-products/{artifact['id']}/versions",
        headers=headers("engineer"),
        json={
            "expected_current_version": 1,
            "change_reason": "Refresh conflicting source",
            "payload": conflicted_payload,
            "refresh_well_design": True,
        },
    )
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["error"]["details"]["field"] == "hole_diameter"
    assert (await client.get(version_path, headers=headers("engineer"))).json()["version"]["version"] == 1
    revised_payload["objectives"] = [{"sequence": 1, "statement": "Synthetic plan only"}]
    revised_payload["risks"] = [{"sequence": 1, "hazard": "Synthetic manual note", "contingency": "Review"}]
    revised = await client.post(
        f"/api/v1/engineering-products/{artifact['id']}/versions",
        headers=headers("engineer"),
        json={
            "expected_current_version": 1,
            "change_reason": "Refresh master design",
            "payload": revised_payload,
            "refresh_well_design": True,
        },
    )
    assert revised.status_code == 201, revised.text
    new_version = revised.json()["version"]
    assert new_version["payload"]["sections"][0]["hole_diameter"]["value_si"] == pytest.approx(0.22)
    assert new_version["payload"]["risks"][0]["hazard"] == "Synthetic manual note"
    assert (
        new_version["payload"]["design_snapshot"]["trajectory_id"] == next_survey.json()["trajectory"]["id"]
    )
    assert new_version["engine_run_ids"] == [next_survey.json()["trajectory"]["engine_run_id"]]
    fresh_path = f"/api/v1/engineering-products/{artifact['id']}/versions/{new_version['id']}"
    fresh = await client.post(fresh_path + "/validate", headers=headers("engineer"))
    assert fresh.status_code == 200, fresh.text
    assert not any(x["code"] == "well_design_snapshot_stale" for x in fresh.json()["validation"]["findings"])
    assert any(x["code"] == "well_design_evidence_incomplete" for x in fresh.json()["validation"]["findings"])
    assert (await client.get(fresh_path + "/exports/json", headers=headers("engineer"))).status_code == 409
    assert (await client.get(version_path, headers=headers("engineer"))).json()["version"]["payload"][
        "sections"
    ][0]["hole_diameter"]["value_si"] == pytest.approx(0.216)
    _, foreign_well, foreign_bore, _ = await _create_well(client, name="Synthetic foreign design")
    cross = await client.post(
        f"/api/v1/wells/{foreign_well}/engineering-products/generate-well-design-draft",
        headers=headers("engineer"),
        json={"title": "Forbidden", "wellbore_id": foreign_bore, "trajectory_id": trajectory["id"]},
    )
    assert cross.status_code in {404, 422}, cross.text


async def test_historical_program_identity_is_distinct_from_current_eligibility(client, db):
    """A real approval chain retains its historical identity without granting export authority."""
    from drillai.db.models import ArtifactVersion
    from drillai.documents.scope import DocumentScope
    from drillai.engineering.service import EngineeringProductService

    project, well, bore, section = await _create_well(client, name="Historical eligibility")
    created = await client.post(
        f"/api/v1/wells/{well}/engineering-products",
        headers=headers("engineer"),
        json={
            "kind": "program",
            "title": "Historical program",
            "project_id": project,
            "wellbore_id": bore,
            "payload": _program_payload(section),
        },
    )
    assert created.status_code == 201, created.text
    program = created.json()
    await _approve(client, program["artifact"]["id"], program["version"]["id"])
    created_proc = await client.post(
        f"/api/v1/wells/{well}/engineering-products",
        headers=headers("engineer"),
        json={
            "kind": "procedure",
            "title": "Historical procedure",
            "project_id": project,
            "wellbore_id": bore,
            "payload": _procedure_payload(),
            "linked_program_version_id": program["version"]["id"],
        },
    )
    assert created_proc.status_code == 201, created_proc.text
    procedure = created_proc.json()
    await _approve(client, procedure["artifact"]["id"], procedure["version"]["id"])
    path = f"/api/v1/engineering-products/{procedure['artifact']['id']}/versions/{procedure['version']['id']}"
    saved_link = procedure["version"]["validation_summary"]["linked_program"]
    initial = (await client.get(path, headers=headers("engineer"))).json()
    assert (initial["linked_program_current_state"], initial["linked_program_eligibility"]) == (
        "approved",
        "eligible",
    )
    new_program = await client.post(
        f"/api/v1/engineering-products/{program['artifact']['id']}/versions",
        headers=headers("engineer"),
        json={
            "expected_current_version": 1,
            "change_reason": "Change fixture program",
            "payload": {**_program_payload(section), "purpose": "Revised synthetic program"},
        },
    )
    assert new_program.status_code == 201, new_program.text
    pending = (await client.get(path, headers=headers("engineer"))).json()
    assert (pending["linked_program_current_state"], pending["linked_program_eligibility"]) == (
        "approved",
        "ineligible",
    )
    assert pending["linked_program_eligibility_reason"] == "revision_not_current"
    assert (await client.get(path + "/exports/json", headers=headers("engineer"))).status_code == 409
    await _approve(client, program["artifact"]["id"], new_program.json()["version"]["id"])
    historical = (await client.get(path, headers=headers("engineer"))).json()
    assert historical["linked_program"] == saved_link
    assert (historical["linked_program_current_state"], historical["linked_program_eligibility"]) == (
        "superseded",
        "ineligible",
    )
    assert historical["linked_program_eligibility_reason"] == "program_not_approved"
    bad = await client.post(
        f"/api/v1/engineering-products/{procedure['artifact']['id']}/versions",
        headers=headers("engineer"),
        json={
            "expected_current_version": 1,
            "change_reason": "Old link",
            "payload": _procedure_payload(),
            "linked_program_version_id": program["version"]["id"],
        },
    )
    assert bad.status_code == 409, bad.text
    rebind = await client.post(
        f"/api/v1/engineering-products/{procedure['artifact']['id']}/versions",
        headers=headers("engineer"),
        json={
            "expected_current_version": 1,
            "change_reason": "Explicit relink",
            "payload": _procedure_payload(),
            "linked_program_version_id": new_program.json()["version"]["id"],
        },
    )
    assert rebind.status_code == 201, rebind.text
    assert rebind.json()["version"]["state"] == "draft"
    await _approve(client, procedure["artifact"]["id"], rebind.json()["version"]["id"])
    historical = (await client.get(path, headers=headers("engineer"))).json()
    assert historical["version"]["state"] == "superseded" and historical["linked_program"] == saved_link
    assert historical["linked_program_current_state"] == "superseded"
    assert (await client.get(path + "/exports/json", headers=headers("engineer"))).status_code == 409
    newpath = f"/api/v1/engineering-products/{procedure['artifact']['id']}/versions/{rebind.json()['version']['id']}"
    assert (await client.get(newpath + "/exports/json", headers=headers("engineer"))).status_code == 200
    async with db.session_factory() as session:
        service = EngineeringProductService(session, org_id=program["artifact"]["org_id"])
        scope = DocumentScope(project_id=project, well_id=well, wellbore_id=bore)
        assert (
            await service._historical_program_state({**saved_link, "version_id": "nonexistent"}, scope)
            == "missing"
        )
        assert (
            await service._historical_program_state({**saved_link, "content_hash": "invalid"}, scope)
            == "corrupt"
        )
        stored = (
            await session.execute(
                select(ArtifactVersion).where(ArtifactVersion.id == program["version"]["id"])
            )
        ).scalar_one()
        stored.payload = {**stored.payload, "purpose": "tampered"}
        await session.flush()
        assert await service._historical_program_state(saved_link, scope) == "corrupt"
        await session.rollback()


async def test_source_decision_preserves_observations_and_revision_history(client):
    """A recorded choice is scoped, optimistic and cannot be forged in a normal revision."""
    import json

    project, well, bore, section = await _create_well(client, name="Synthetic reconciliation")
    auth = headers("engineer")
    assert (
        await client.patch(
            f"/api/v1/wellbores/{bore}/sections/{section}",
            headers=headers("well_manager"),
            json={"hole_diameter_si": 0.22},
        )
    ).status_code == 200
    body = _program_payload(section)
    body["sections"][0]["hole_diameter"] = {
        "state": "conflicting",
        "dimension": "length",
        "reason": "Different synthetic values",
        "observations": [
            {"value": 216, "unit": "mm", "source_kind": "operator_entered"},
            {"value": 0.217, "unit": "m", "source_kind": "operator_entered"},
        ],
    }
    created = await client.post(
        f"/api/v1/wells/{well}/engineering-products",
        headers=auth,
        json={
            "kind": "program",
            "title": "Conflicting",
            "project_id": project,
            "wellbore_id": bore,
            "payload": body,
        },
    )
    assert created.status_code == 201, created.text
    art, old = created.json()["artifact"]["id"], created.json()["version"]["id"]
    endpoint = f"/api/v1/engineering-products/{art}/reconcile-source"
    decision = {
        "expected_current_version": 1,
        "section_id": section,
        "field": "hole_diameter",
        "decision": "observation",
        "observation_index": 0,
        "expected_master_value_si": 0.22,
        "reason": "Reviewed original synthetic observation",
    }
    validation = await client.post(f"/api/v1/engineering-products/{art}/versions/{old}/validate", headers=auth)
    assert validation.status_code == 200 and validation.json()["validation"]["state"] == "blocked"
    stale_master = await client.post(endpoint, headers=auth, json={**decision, "expected_master_value_si": 0.23})
    assert stale_master.status_code == 409
    forged = dict(body)
    import copy
    forged = copy.deepcopy(forged)
    forged["sections"][0]["hole_diameter"] = _quantity(0.216, "m")
    no_decision = await client.post(f"/api/v1/engineering-products/{art}/versions", headers=auth,
        json={"expected_current_version": 1, "change_reason": "Skip decision", "payload": forged})
    assert no_decision.status_code == 409, no_decision.text
    h = {**auth, "Idempotency-Key": "synthetic-decision"}
    result = await client.post(endpoint, headers=h, json=decision)
    assert result.status_code == 201, result.text
    version = result.json()["version"]
    selected = version["payload"]["sections"][0]["hole_diameter"]
    assert selected["value_si"] == pytest.approx(0.216)
    record = version["payload"]["source_reconciliations"][0]
    assert record["actor"] and record["decided_at"] and record["prior_revision_id"] == old
    assert len(json.loads(record["before_json"])["observations"]) == 2
    assert json.loads(record["master_json"])["value"] == 0.22
    assert (await client.post(endpoint, headers=h, json=decision)).json()["version"]["id"] == version["id"]
    assert (await client.post(endpoint, headers=auth, json=decision)).status_code == 409
    old_read = await client.get(f"/api/v1/engineering-products/{art}/versions/{old}", headers=auth)
    assert old_read.json()["version"]["payload"]["sections"][0]["hole_diameter"]["state"] == "conflicting"

    def editable(value):
        if isinstance(value, list):
            return [editable(x) for x in value]
        if isinstance(value, dict):
            return {
                k: editable(v)
                for k, v in value.items()
                if k not in {"value_si", "canonical_unit", "entered_by", "entered_at"}
            }
        return value

    tampered = editable(version["payload"])
    tampered["source_reconciliations"][0]["reason"] = "forged"
    attempt = await client.post(
        f"/api/v1/engineering-products/{art}/versions",
        headers=auth,
        json={"expected_current_version": 2, "change_reason": "Tamper", "payload": tampered},
    )
    assert attempt.status_code == 422, attempt.text
