"""Run a standalone assistant-contract smoke demonstration without a database or network."""

from __future__ import annotations

import json

from drillai.assistant import Answer, Citation, Claim


def main() -> None:
    citation = Citation(
        document_id="demo-program-001",
        chunk_id="demo-chunk-001",
        page_number=2,
        quote="The planned mud weight is 12.5 ppg.",
        source_locator="synthetic program fixture, page 2",
    )
    answer = Answer(
        question="What mud weight is planned?",
        language="en",
        facts=[Claim(text="The planned mud weight is 12.5 ppg.", citations=[citation])],
        evidence=[citation],
        provider_key="stub",
        retrieval_mode="fixture",
    )
    answer.validate_integrity()
    print(json.dumps({"validated": True, **answer.model_dump(mode="json")}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
