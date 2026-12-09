"""Only the citations an answer actually uses are returned to the UI.

These tests stub ``_generate`` so the exact marker set in the answer is controlled, which is the
only way to prove the trimming logic independently of a language model. The deterministic
``extractive`` provider always cites its top three excerpts, so it cannot exercise the subset case.
"""

from __future__ import annotations

import asyncio

from drillai.assistant.service import AssistantService
from drillai.assistant.settings import AssistantSettings


def _service(tmp_path) -> AssistantService:
    service = AssistantService(AssistantSettings(data_dir=tmp_path / "assistant", provider="extractive"))
    # Three distinct single-term documents so a query of all three terms returns three ranked hits.
    service.store.add_document(
        filename="mud.txt", media_type="text/plain", raw=b"mudweight was 1250 kg/m3",
        pages=["mudweight was 1250 kg/m3"], chunk_chars=1200, overlap=150,
    )
    service.store.add_document(
        filename="casing.txt", media_type="text/plain", raw=b"casingshoe set at 1850 m",
        pages=["casingshoe set at 1850 m"], chunk_chars=1200, overlap=150,
    )
    service.store.add_document(
        filename="kick.txt", media_type="text/plain", raw=b"kicktolerance was 0.4 SG",
        pages=["kicktolerance was 0.4 SG"], chunk_chars=1200, overlap=150,
    )
    return service


def test_used_markers_orders_and_deduplicates() -> None:
    assert AssistantService._used_markers("A [3] B [1] C [3] D [1].") == [3, 1]
    assert AssistantService._used_markers("only [2].") == [2]
    assert AssistantService._used_markers("no markers here") == []


def test_only_cited_hits_are_returned(tmp_path, monkeypatch) -> None:
    service = _service(tmp_path)
    hits = service.store.search("mudweight casingshoe kicktolerance", top_k=8)
    assert len(hits) >= 3, "the query should retrieve all three single-term documents"

    async def _cite_two(question, hits, *, use_cloud, history=None):  # noqa: ANN001, ARG001
        # Cite only the first and third retrieved hits, in reverse textual order.
        return "Third point [3]. First point [1].", "stub-model", "local"

    monkeypatch.setattr(service, "_generate", _cite_two)
    message = asyncio.run(
        service.ask(question="mudweight casingshoe kicktolerance", conversation_id=None, document_ids=None, use_cloud=False)
    )["message"]

    indices = [citation["index"] for citation in message["citations"]]
    assert indices == [3, 1], "only the markers used, in first-appearance order"
    # Each returned citation must be the hit at that 1-based position, so [N] in the text matches.
    assert message["citations"][0]["filename"] == hits[2].filename
    assert message["citations"][1]["filename"] == hits[0].filename


def test_duplicate_markers_collapse_to_one_source(tmp_path, monkeypatch) -> None:
    service = _service(tmp_path)

    async def _cite_one_twice(question, hits, *, use_cloud, history=None):  # noqa: ANN001, ARG001
        return "Mud weight is as stated [1], confirmed again [1].", "stub-model", "local"

    monkeypatch.setattr(service, "_generate", _cite_one_twice)
    message = asyncio.run(
        service.ask(question="mudweight casingshoe kicktolerance", conversation_id=None, document_ids=None, use_cloud=False)
    )["message"]

    assert [citation["index"] for citation in message["citations"]] == [1]
