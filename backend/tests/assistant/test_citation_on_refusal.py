"""A refusal answer must never carry supporting citations, even when hits exist."""

from __future__ import annotations

import asyncio

import pytest

from drillai.assistant.service import REFUSAL, AssistantService
from drillai.assistant.settings import AssistantSettings


def _service(tmp_path) -> AssistantService:
    return AssistantService(AssistantSettings(data_dir=tmp_path / "assistant", provider="extractive"))


def test_refusal_clears_citations_even_when_hits_exist(tmp_path, monkeypatch) -> None:
    service = _service(tmp_path)
    service.store.add_document(
        filename="d.txt", media_type="text/plain", raw=b"hole cleaning was adequate",
        pages=["hole cleaning was adequate"], chunk_chars=1200, overlap=150,
    )

    async def _refuse(question, hits, *, use_cloud):  # noqa: ANN001, ARG001
        assert hits, "this regression only matters when retrieval returned hits"
        return REFUSAL, "stub-model", "local"

    monkeypatch.setattr(service, "_generate", _refuse)
    result = asyncio.run(
        service.ask(question="hole cleaning", conversation_id=None, document_ids=None, use_cloud=False)
    )
    message = result["message"]
    assert message["content"] == REFUSAL
    assert message["citations"] == []


def test_cited_answer_keeps_its_citations(tmp_path) -> None:
    service = _service(tmp_path)
    service.store.add_document(
        filename="d.txt", media_type="text/plain", raw=b"stuck pipe occurred at 3120 m",
        pages=["stuck pipe occurred at 3120 m"], chunk_chars=1200, overlap=150,
    )
    result = asyncio.run(
        service.ask(question="stuck pipe", conversation_id=None, document_ids=None, use_cloud=False)
    )
    message = result["message"]
    assert message["content"] != REFUSAL
    assert message["citations"], "an answer built from sources must keep its citations"
    assert message["citations"][0]["filename"] == "d.txt"
