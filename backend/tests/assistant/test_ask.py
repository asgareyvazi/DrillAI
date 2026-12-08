from __future__ import annotations

import socket
from pathlib import Path
from types import SimpleNamespace

import pytest

from drillai.assistant.ask import ask
from drillai.assistant.corpus import ingest_file
from drillai.db.models import Document, DocumentChunk, DocumentRegion
from drillai.ingestion.storage import MemoryBlobStore
from drillai.rag.retriever import RetrievalQuery, retrieve

FIXTURES = Path(__file__).parents[1] / "fixtures" / "corpus"


@pytest.fixture(autouse=True)
def local_blob_store(session):  # type: ignore[no-untyped-def]
    session.info["drillai_assistant_blob_store"] = MemoryBlobStore()
    session.info["drillai_assistant_ocr_provider"] = None


async def _load_program(session, corpus_id: str = "ask-corpus") -> str:
    result = await ingest_file(session, FIXTURES / "program_well_A.pdf", corpus_id=corpus_id)
    return result.document_id


async def test_answerable_question_is_offline_and_cites_exact_stored_source(session, monkeypatch) -> None:
    document_id = await _load_program(session)
    document = await session.get(Document, document_id)

    def no_network(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("assistant attempted to create a socket")

    monkeypatch.setattr(socket, "socket", no_network)
    answer = await ask(session, "What is the planned mud weight in the hole section?", corpus_id="ask-corpus")
    assert answer.facts
    assert answer.evidence
    claim = answer.facts[0]
    citation = claim.citations[0]
    assert citation.document_id == document_id
    assert citation.chunk_id
    assert citation.char_start is not None and citation.char_end is not None
    chunk = await session.get(DocumentChunk, citation.chunk_id)
    region = await session.get(DocumentRegion, chunk.region_id)
    source = region.text or chunk.text
    assert citation.quote == source[citation.char_start:citation.char_end]
    assert citation.quote in chunk.text
    assert claim.text == citation.quote
    assert citation.page_number == chunk.page_number
    assert document.org_id == chunk.org_id
    answer.validate_integrity()


async def test_out_of_corpus_refusal_does_not_call_provider(session) -> None:
    class ProviderSpy:
        name = "spy"
        called = False

        async def complete(self, request):  # type: ignore[no-untyped-def]
            self.called = True
            raise AssertionError("provider must not be called for an out-of-corpus question")

    await _load_program(session)
    provider = ProviderSpy()
    answer = await ask(
        session,
        "What is the thermal conductivity of lunar ice?",
        corpus_id="ask-corpus",
        provider=provider,
    )
    assert answer.unknown[0].reason == "not_in_corpus"
    assert provider.called is False
    assert answer.facts == []


async def test_injected_invented_number_is_rejected_to_unknown(session) -> None:
    document_id = await _load_program(session)
    document = await session.get(Document, document_id)
    retrieval = await retrieve(
        session,
        document.org_id,
        RetrievalQuery(text="planned mud weight", mode="lexical", limit=3, project_id=document.project_id),
    )
    chunk_id = retrieval.hits[0].chunk_id

    class InventingProvider:
        name = "injected-model"

        async def complete(self, request):  # type: ignore[no-untyped-def]
            return SimpleNamespace(
                structured={
                    "facts": [
                        {
                            "text": "The planned mud weight is 99.9 ppg.",
                            "citations": [{"chunk_id": chunk_id}],
                        }
                    ]
                },
                text="{}",
            )

    answer = await ask(
        session,
        "What is the planned mud weight?",
        corpus_id="ask-corpus",
        mode="lexical",
        provider=InventingProvider(),
    )
    assert answer.facts == []
    assert any(item.reason == "unsupported_claim" for item in answer.unknown)


async def test_unit_mismatch_is_not_grounded(session) -> None:
    document_id = await _load_program(session)
    document = await session.get(Document, document_id)
    retrieval = await retrieve(
        session,
        document.org_id,
        RetrievalQuery(text="planned mud weight 10.8 ppg", mode="lexical", limit=3, project_id=document.project_id),
    )
    chunk_id = retrieval.hits[0].chunk_id

    class WrongUnitProvider:
        name = "wrong-unit-model"

        async def complete(self, request):  # type: ignore[no-untyped-def]
            return SimpleNamespace(
                structured={
                    "facts": [
                        {
                            "text": "The planned mud weight is 10.8 kg/m3.",
                            "citations": [{"chunk_id": chunk_id}],
                        }
                    ]
                },
                text="{}",
            )

    answer = await ask(
        session,
        "What is the planned mud weight?",
        corpus_id="ask-corpus",
        mode="lexical",
        provider=WrongUnitProvider(),
    )
    assert answer.facts == []
    assert any(item.reason == "unsupported_claim" for item in answer.unknown)


async def test_persian_question_returns_persian_source_without_translation(session) -> None:
    await ingest_file(session, FIXTURES / "persian_program.txt", corpus_id="persian-ask")
    question = "وزنهای گلهای برنامههای حفاری در مقاطع چاهها چیست؟"
    answer = await ask(session, question, corpus_id="persian-ask", mode="lexical")
    assert answer.language == "fa"
    assert answer.facts
    quote = answer.facts[0].citations[0].quote
    assert "وزن گل" in quote
    assert quote in (FIXTURES / "persian_program.txt").read_text(encoding="utf-8")
    assert "mud weight" not in quote.casefold()


def test_unit_guard_requires_matching_units() -> None:
    from drillai.assistant.ask import _units_match

    assert _units_match("Mud weight is 10.8 ppg.", "Mud weight is 10.8 ppg.")
    assert not _units_match("Mud weight is 10.8 kg/m3.", "Mud weight is 10.8 ppg.")


async def test_question_number_absent_from_sources_is_not_answered_as_fact(session) -> None:
    await _load_program(session)
    answer = await ask(
        session,
        "What is the planned mud weight at the 99.9 m depth?",
        corpus_id="ask-corpus",
        mode="lexical",
    )
    assert answer.facts == []
    assert answer.unknown[0].reason == "not_in_corpus"
    assert all("99.9" not in fact.text for fact in answer.facts)
