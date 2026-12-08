from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import func, select

from drillai.assistant.corpus import corpus_scope_key, ingest_file, list_corpus, remove_document
from drillai.db.models import Document, DocumentChunk, DocumentPage
from drillai.ingestion.ocr import OcrLine
from drillai.ingestion.storage import MemoryBlobStore
from drillai.rag.retriever import RetrievalQuery, retrieve

FIXTURES = Path(__file__).parents[1] / "fixtures" / "corpus"


@pytest.fixture(autouse=True)
def local_blob_store(session):  # type: ignore[no-untyped-def]
    session.info["drillai_assistant_blob_store"] = MemoryBlobStore()
    session.info["drillai_assistant_ocr_provider"] = None


async def test_fixtures_ingest_with_chunks_language_and_expected_types(session) -> None:
    expected = {
        "program_well_A.pdf": ("program", "en"),
        "procedure_tripping.docx": ("procedure", "en"),
        "casing_tally.xlsx": ("unknown", "en"),
        "standard_clauses.txt": ("standard", "en"),
        "program_well_A_rev_b.txt": ("program", "en"),
        "persian_program.txt": ("program", "fa"),
    }
    assert all(path.stat().st_size < 200_000 for path in FIXTURES.iterdir() if path.is_file())
    for filename, (expected_type, expected_language) in expected.items():
        result = await ingest_file(session, FIXTURES / filename, corpus_id=f"typed-{filename}")
        assert result.chunk_count > 0
        assert result.doc_type == expected_type
        assert result.doc_type_confidence >= 0.6 if expected_type != "unknown" else True
        assert result.detected_language == expected_language
        assert result.page_count >= 1


async def test_lexical_retrieval_returns_verbatim_pdf_source_on_the_correct_page(session) -> None:
    result = await ingest_file(session, FIXTURES / "program_well_A.pdf", corpus_id="retrieval")
    document = await session.get(Document, result.document_id)
    hits = await retrieve(
        session,
        document.org_id,
        RetrievalQuery(
            text="mud weight 12 1/4 in section 10.8 ppg",
            mode="lexical",
            limit=5,
            project_id=corpus_scope_key("retrieval"),
        ),
    )
    assert hits.hits
    hit = hits.hits[0]
    page = (
        await session.execute(
            select(DocumentPage).where(
                DocumentPage.document_id == result.document_id,
                DocumentPage.page_number == hit.page_number,
            )
        )
    ).scalar_one()
    assert hit.text in (page.text or "")
    assert hit.page_number == 2
    assert "10.8 ppg" in hit.text


async def test_duplicate_upload_returns_existing_without_adding_chunks(session, monkeypatch) -> None:
    fixture = FIXTURES / "program_well_A.pdf"
    first = await ingest_file(session, fixture, corpus_id="dedupe")
    chunks_before = await session.scalar(
        select(func.count()).select_from(DocumentChunk).where(DocumentChunk.document_id == first.document_id)
    )
    import drillai.assistant.corpus as corpus_module

    async def pipeline_must_not_run(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("duplicate re-entered parsing/ingestion pipeline")

    monkeypatch.setattr(corpus_module.IngestionPipeline, "ingest", pipeline_must_not_run)
    duplicate = await ingest_file(session, fixture, corpus_id="dedupe")
    chunks_after = await session.scalar(
        select(func.count()).select_from(DocumentChunk).where(DocumentChunk.document_id == first.document_id)
    )
    assert duplicate.already_present is True
    assert duplicate.document_id == first.document_id
    assert duplicate.sha256 == first.sha256
    assert duplicate.chunk_count == first.chunk_count
    assert chunks_after == chunks_before


async def test_corpus_isolation_listing_and_removal(session) -> None:
    fixture = FIXTURES / "program_well_A.pdf"
    first = await ingest_file(session, fixture, corpus_id="corpus-a")
    second = await ingest_file(session, fixture, corpus_id="corpus-b")
    assert first.document_id != second.document_id
    summaries = await list_corpus(session, "corpus-a")
    assert len(summaries) == 1
    assert summaries[0].document_id == first.document_id
    assert summaries[0].title == fixture.name
    assert summaries[0].chunks > 0
    assert summaries[0].language == "en"

    assert await remove_document(session, first.document_id) is True
    remaining = await session.scalar(
        select(func.count()).select_from(DocumentChunk).where(DocumentChunk.document_id == first.document_id)
    )
    assert remaining == 0
    assert await list_corpus(session, "corpus-a") == []
    assert [item.document_id for item in await list_corpus(session, "corpus-b")] == [second.document_id]
    assert await remove_document(session, first.document_id) is False


async def test_scanned_pdf_applies_existing_ocr_path_when_available(session) -> None:
    class FixtureOcr:
        name = "fixture-ocr"
        version = "synthetic-1"
        languages = "eng"

        def availability(self) -> tuple[bool, str | None]:
            return True, None

        def recognize(self, image_png: bytes) -> list[OcrLine]:
            assert image_png.startswith(b"\x89PNG")
            return [
                OcrLine(
                    "Synthetic Drilling Program for the 12 1/4 in hole section. "
                    "The mud weight window is 10.5 to 11.0 ppg with a planned mud weight of 10.8 ppg.",
                    0.99,
                    (80, 100, 800, 90),
                )
            ]

    session.info["drillai_assistant_ocr_provider"] = FixtureOcr()
    result = await ingest_file(session, FIXTURES / "scanned_program.pdf", corpus_id="ocr")
    assert result.ocr_applied is True
    assert result.doc_type == "program"
    assert result.chunk_count > 0
    page = (
        await session.execute(select(DocumentPage).where(DocumentPage.document_id == result.document_id))
    ).scalar_one()
    assert page.ocr_applied is True
    assert "OCR was unavailable" not in " ".join(result.warnings)


async def test_scanned_pdf_without_ocr_retains_explicit_warning(session) -> None:
    result = await ingest_file(session, FIXTURES / "scanned_program.pdf", corpus_id="no-ocr")
    assert result.ocr_applied is False
    assert any("OCR was unavailable" in warning for warning in result.warnings)
