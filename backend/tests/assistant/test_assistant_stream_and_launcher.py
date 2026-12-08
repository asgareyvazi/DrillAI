"""Streaming contract and local UI static-file boundary for the standalone assistant."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from drillai.api.assistant_app import create_assistant_app
from drillai.assistant.launcher import _safe_static_file, mount_frontend
from drillai.assistant.settings import AssistantSettings

REFUSAL = "The available documents do not contain enough evidence to answer this question."


def _client(tmp_path) -> TestClient:
    settings = AssistantSettings(data_dir=tmp_path / "assistant", provider="extractive", cloud_enabled=False)
    return TestClient(create_assistant_app(settings))


def _events(response) -> list[dict[str, object]]:
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


def test_stream_returns_status_then_cited_answer(tmp_path) -> None:
    with _client(tmp_path) as client:
        payload = b"The 12.25 inch section used a mud weight of 1250 kg/m3 at 2450 m."
        assert client.post("/api/v1/assistant/documents", files={"file": ("ddr.txt", payload, "text/plain")}).status_code == 201
        response = client.post("/api/v1/assistant/ask/stream", json={"question": "mud weight 12.25 inch section"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-ndjson")
    events = _events(response)
    assert [event["type"] for event in events] == ["status", "answer"]
    message = events[-1]["message"]
    assert "[1]" in message["content"]
    assert message["citations"][0]["filename"] == "ddr.txt"


def test_stream_refuses_without_evidence(tmp_path) -> None:
    with _client(tmp_path) as client:
        response = client.post("/api/v1/assistant/ask/stream", json={"question": "kick tolerance at the shoe"})
    answer = _events(response)[-1]
    assert answer["type"] == "answer"
    assert answer["message"]["content"] == REFUSAL
    assert answer["message"]["citations"] == []


def test_stream_reports_blocked_cloud_as_error_event(tmp_path) -> None:
    with _client(tmp_path) as client:
        client.post("/api/v1/assistant/documents", files={"file": ("a.txt", b"mud weight 1250 kg/m3", "text/plain")})
        response = client.post("/api/v1/assistant/ask/stream", json={"question": "mud weight", "use_cloud": True})
    last = _events(response)[-1]
    assert last == {"type": "error", "status": 403, "message": last["message"]}
    assert "cloud" in str(last["message"]).lower()


def test_static_file_guard_blocks_traversal(tmp_path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>ui</html>", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    assert _safe_static_file(dist, "index.html") == (dist / "index.html").resolve()
    assert _safe_static_file(dist, "../secret.txt") is None


def test_spa_fallback_serves_index_for_client_routes(tmp_path) -> None:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>DrillAI UI</html>", encoding="utf-8")
    settings = AssistantSettings(data_dir=tmp_path / "assistant", provider="extractive")
    app = create_assistant_app(settings)
    mount_frontend(app, dist)
    with TestClient(app) as client:
        assert "DrillAI UI" in client.get("/assistant").text
        assert client.get("/api/v1/assistant/health").json()["status"] == "ok"
