"""Behavioural tests for the standalone assistant: citation discipline and engine authority."""

from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from drillai.api.assistant_app import create_assistant_app
from drillai.assistant.service import AssistantService, UnsupportedDocument
from drillai.assistant.settings import AssistantSettings


@pytest.fixture()
def settings(tmp_path) -> AssistantSettings:
    return AssistantSettings(data_dir=tmp_path / "assistant", provider="extractive", cloud_enabled=False)


@pytest.fixture()
def client(settings) -> TestClient:
    with TestClient(create_assistant_app(settings)) as test_client:
        yield test_client


def _pdf(lines: list[str]) -> bytes:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    for index, line in enumerate(lines):
        pdf.drawString(72, 760 - index * 16, line)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def test_text_document_is_chunked_and_deduplicated(client: TestClient) -> None:
    payload = b"The 12.25 inch section was drilled to 2450 m with a mud weight of 1250 kg/m3."
    first = client.post("/api/v1/assistant/documents", files={"file": ("section.txt", payload, "text/plain")})
    assert first.status_code == 201
    assert first.json()["created"] is True
    assert first.json()["document"]["chunk_count"] >= 1

    second = client.post("/api/v1/assistant/documents", files={"file": ("copy.txt", payload, "text/plain")})
    assert second.json()["created"] is False
    assert len(client.get("/api/v1/assistant/documents").json()) == 1


def test_pdf_pages_are_extracted(client: TestClient) -> None:
    raw = _pdf(["Casing shoe set at 1850 m MD.", "Leak off test gave 1.62 SG equivalent."])
    response = client.post("/api/v1/assistant/documents", files={"file": ("report.pdf", raw, "application/pdf")})
    assert response.status_code == 201
    assert response.json()["document"]["page_count"] == 1


def test_unsupported_extension_is_rejected(client: TestClient) -> None:
    response = client.post("/api/v1/assistant/documents", files={"file": ("a.exe", b"MZ", "application/octet-stream")})
    assert response.status_code == 422


def test_answer_without_matching_documents_refuses(client: TestClient) -> None:
    response = client.post("/api/v1/assistant/ask", json={"question": "What was the kick tolerance?"})
    assert response.status_code == 200
    assert "not contain enough evidence" in response.json()["message"]["content"]
    assert response.json()["message"]["citations"] == []


def test_answer_carries_page_level_citations(client: TestClient) -> None:
    client.post(
        "/api/v1/assistant/documents",
        files={"file": ("daily.txt", b"Stuck pipe occurred at 3120 m while pulling out of hole.", "text/plain")},
    )
    response = client.post("/api/v1/assistant/ask", json={"question": "stuck pipe depth"})
    body = response.json()["message"]
    assert body["citations"], "an answer built from sources must carry citations"
    citation = body["citations"][0]
    assert citation["filename"] == "daily.txt"
    assert citation["page"] == 1
    assert citation["quote"]


def test_conversation_history_is_persisted(client: TestClient) -> None:
    first = client.post("/api/v1/assistant/ask", json={"question": "first question"}).json()
    conversation_id = first["conversation_id"]
    client.post("/api/v1/assistant/ask", json={"question": "second question", "conversation_id": conversation_id})
    messages = client.get(f"/api/v1/assistant/conversations/{conversation_id}/messages").json()
    assert [message["role"] for message in messages] == ["user", "assistant", "user", "assistant"]


def test_cloud_requires_explicit_enablement(client: TestClient) -> None:
    client.post("/api/v1/assistant/documents", files={"file": ("d.txt", b"mud weight 1250 kg/m3", "text/plain")})
    response = client.post("/api/v1/assistant/ask", json={"question": "mud weight", "use_cloud": True})
    assert response.status_code == 403


def test_non_loopback_default_endpoint_is_refused(tmp_path) -> None:
    service = AssistantService(
        AssistantSettings(data_dir=tmp_path / "a", provider="ollama", base_url="https://api.example.com/v1")
    )
    with pytest.raises(PermissionError):
        service._endpoint(use_cloud=False)


def test_citation_guard_rejects_uncited_and_invented_markers(tmp_path) -> None:
    service = AssistantService(AssistantSettings(data_dir=tmp_path / "b", provider="extractive"))
    service.store.add_document(
        filename="x.txt", media_type="text/plain", raw=b"hole cleaning was adequate",
        pages=["hole cleaning was adequate"], chunk_chars=1200, overlap=150,
    )
    hits = service.store.search("hole cleaning", top_k=4)
    assert hits
    assert "not contain enough evidence" in service._ensure_cited("The ECD was 1.42 SG.", hits)
    assert "not contain enough evidence" in service._ensure_cited("Adequate [9].", hits)
    assert service._ensure_cited("Hole cleaning was adequate [1].", hits) == "Hole cleaning was adequate [1]."


def test_engine_catalogue_is_exposed(client: TestClient) -> None:
    engines = client.get("/api/v1/assistant/engines").json()
    keys = {engine["key"] for engine in engines}
    assert keys, "the deterministic engine catalogue must not be empty"
    assert any("kill" in key or "well_control" in key for key in keys)


def test_engine_numbers_come_from_the_deterministic_engine(client: TestClient) -> None:
    engines = client.get("/api/v1/assistant/engines").json()
    key = next(engine["key"] for engine in engines if "kill" in engine["key"] or "well_control" in engine["key"])
    response = client.post(
        f"/api/v1/assistant/engines/{key}/run",
        json={
            "inputs": {
                "tvd_si": 3000.0,
                "current_mud_weight_si": 1200.0,
                "sidpp_si": 3_000_000.0,
                "slow_circulating_pressure_si": 5_000_000.0,
                "strokes_to_bit": 800.0,
                "annulus_strokes": 1600.0,
            }
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["outputs"]["kill_mud_weight_si"] > 1200.0
    assert body["version"]
    assert "schedule" in body["outputs"]


def test_engine_rejects_invalid_inputs(client: TestClient) -> None:
    engines = client.get("/api/v1/assistant/engines").json()
    key = next(engine["key"] for engine in engines if "kill" in engine["key"] or "well_control" in engine["key"])
    response = client.post(f"/api/v1/assistant/engines/{key}/run", json={"inputs": {"tvd_si": -1.0}})
    assert response.status_code == 422


def test_health_reports_local_posture(client: TestClient) -> None:
    body = client.get("/api/v1/assistant/health").json()
    assert body["status"] == "ok"
    assert body["cloud_enabled"] is False


def test_path_traversal_filename_is_rejected(tmp_path) -> None:
    service = AssistantService(AssistantSettings(data_dir=tmp_path / "c", provider="extractive"))
    import asyncio

    with pytest.raises(UnsupportedDocument):
        asyncio.run(service.ingest("../../evil.txt", b"data"))
