"""Ingest and list the committed synthetic drilling corpus using only local services."""

from __future__ import annotations

import asyncio
from pathlib import Path

from drillai.assistant.corpus import IngestResult, ingest_file, list_corpus
from drillai.db.session import Database
from drillai.ingestion.storage import MemoryBlobStore

FIXTURES = Path(__file__).parents[1] / "tests" / "fixtures" / "corpus"


async def run() -> tuple[list[tuple[str, IngestResult]], list[object], IngestResult]:
    database = Database(url="sqlite+aiosqlite:///:memory:")
    await database.create_all()
    rows: list[tuple[str, IngestResult]] = []
    try:
        async with database.session_factory() as session:
            session.info["drillai_assistant_blob_store"] = MemoryBlobStore()
            for path in sorted(FIXTURES.glob("*")):
                if path.is_file() and path.suffix != ".py":
                    rows.append((path.name, await ingest_file(session, path, corpus_id="demo")))
            summaries = await list_corpus(session, "demo")
            repeated = await ingest_file(session, FIXTURES / "program_well_A.pdf", corpus_id="demo")
            await session.commit()
    finally:
        await database.dispose()
    return rows, summaries, repeated


def main() -> None:
    rows, summaries, repeated = asyncio.run(run())
    print("filename\tdoc_type\tconfidence\tlanguage\tpages\tchunks\tOCR\tduplicate\twarnings")
    for filename, result in rows:
        print(
            f"{filename}\t{result.doc_type}\t{result.doc_type_confidence:.3f}\t"
            f"{result.detected_language}\t{result.page_count}\t{result.chunk_count}\t"
            f"{result.ocr_applied}\t{result.already_present}\t{' | '.join(result.warnings) or '-'}"
        )
    print("\nCorpus listing")
    print("document_id\ttitle\tdoc_type\tpages\tchunks\tlanguage\tingested_at")
    for item in summaries:
        print(
            f"{item.document_id}\t{item.title}\t{item.doc_type}\t{item.pages}\t{item.chunks}\t"
            f"{item.language}\t{item.ingested_at.isoformat()}"
        )
    print(f"\nRe-ingest program_well_A.pdf: already_present={repeated.already_present}")


if __name__ == "__main__":
    main()
