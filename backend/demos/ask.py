"""Ask five grounded English/Persian questions against a local synthetic corpus."""

from __future__ import annotations

import asyncio
from pathlib import Path

from drillai.assistant.ask import ask
from drillai.assistant.contracts import Answer
from drillai.assistant.corpus import ingest_file
from drillai.db.session import Database
from drillai.ingestion.storage import MemoryBlobStore

FIXTURES = Path(__file__).parents[1] / "tests" / "fixtures" / "corpus"
QUESTIONS = (
    ("What mud weight is planned for the 12 1/4 in hole section?", "demo"),
    ("What casing size and weight are listed in the casing program?", "demo"),
    ("وزن گل در مقطع چاه چیست؟", "demo"),
    ("What is the lunar ice thermal conductivity?", "demo"),
    ("What is the planned mud weight at the 99.9 m depth?", "demo"),
)


async def run() -> list[Answer]:
    database = Database(url="sqlite+aiosqlite:///:memory:")
    await database.create_all()
    answers: list[object] = []
    try:
        async with database.session_factory() as session:
            session.info["drillai_assistant_blob_store"] = MemoryBlobStore()
            session.info["drillai_assistant_ocr_provider"] = None
            for path in sorted(FIXTURES.glob("*")):
                if path.is_file() and path.suffix != ".py":
                    await ingest_file(session, path, corpus_id="demo")
            for question, corpus in QUESTIONS:
                answers.append(await ask(session, question, corpus_id=corpus, mode="hybrid"))
    finally:
        await database.dispose()
    return answers


def main() -> None:
    for index, answer in enumerate(asyncio.run(run()), start=1):
        print(f"\nQ{index}: {answer.question}")
        print(f"Language: {answer.language} | provider: {answer.provider_key} | retrieval: {answer.retrieval_mode}")
        print("1. Facts")
        for claim in answer.facts:
            print(f"   - {claim.text}")
        print("2. Calculations")
        for calculation in answer.calculations:
            print(f"   - {calculation.engine_key} {calculation.outputs} (run={calculation.engine_run_id})")
        print("3. Evidence and citations")
        for citation in answer.evidence:
            print(
                f"   - {citation.document_id} p.{citation.page_number} "
                f"[{citation.char_start}:{citation.char_end}]: {citation.quote}"
            )
        print("4. Inference")
        for claim in answer.inference:
            print(f"   - {claim.text}")
        print("5. Recommendations")
        for claim in answer.recommendation:
            print(f"   - {claim.text}")
        print("6. Unknowns and conflicts")
        for unknown in answer.unknown:
            print(f"   - unknown ({unknown.reason}): {unknown.question_part}")
        for conflict in answer.conflicts:
            print(f"   - conflict: {conflict.topic}")


if __name__ == "__main__":
    main()
