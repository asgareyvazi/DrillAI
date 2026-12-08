from __future__ import annotations

from pathlib import Path

import pytest

from drillai.assistant.ask import ask
from drillai.assistant.corpus import ingest_file
from drillai.ingestion.storage import MemoryBlobStore

FIXTURES = Path(__file__).parents[1] / "fixtures" / "corpus"


@pytest.fixture(autouse=True)
def local_blob_store(session):  # type: ignore[no-untyped-def]
    session.info["drillai_assistant_blob_store"] = MemoryBlobStore()
    session.info["drillai_assistant_ocr_provider"] = None


async def test_question_prefers_cited_numeric_casing_dimensions_over_section_heading(session) -> None:
    await ingest_file(session, FIXTURES / "program_well_A.pdf", corpus_id="numeric-answer")
    answer = await ask(
        session,
        "What casing size and weight are listed in the casing program?",
        corpus_id="numeric-answer",
        mode="lexical",
    )
    assert answer.facts
    text = answer.facts[0].text
    assert "9 5/8 in casing" in text
    assert "47 lb/ft" in text
    assert answer.facts[0].citations[0].quote == text
