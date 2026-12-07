from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from drillai.assistant.contracts import Answer, CalculationRecord, Citation, Claim, Conflict, Unknown


@pytest.fixture
def citation() -> Citation:
    return Citation(
        document_id="doc-1",
        chunk_id="chunk-1",
        page_number=2,
        quote="The planned mud weight is 12.5 ppg.",
        source_locator="Program.pdf page 2",
        char_start=10,
        char_end=45,
        score=0.91,
    )


def test_answer_contract_round_trips_and_validates_grounded_claim(citation: Citation) -> None:
    answer = Answer(
        question="What mud weight is planned?",
        language="en",
        facts=[Claim(text="The planned mud weight is 12.5 ppg.", citations=[citation])],
        evidence=[citation],
        generated_at=datetime(2026, 12, 7, tzinfo=UTC),
        provider_key="stub",
        retrieval_mode="hybrid",
    )
    answer.validate_integrity()
    restored = Answer.model_validate_json(answer.model_dump_json())
    restored.validate_integrity()
    assert restored == answer


def test_claim_requires_a_citation() -> None:
    with pytest.raises(ValidationError, match="at least 1 item"):
        Claim(text="Unsupported statement.", citations=[])


def test_claim_citation_must_appear_in_evidence(citation: Citation) -> None:
    other = citation.model_copy(update={"chunk_id": "chunk-not-listed"})
    answer = Answer(
        question="What is stated?",
        language="en",
        facts=[Claim(text="No numeric claim.", citations=[other])],
        evidence=[citation],
        provider_key="stub",
        retrieval_mode="hybrid",
    )
    with pytest.raises(ValueError, match="absent from answer evidence"):
        answer.validate_integrity()


def test_number_in_claim_must_be_in_quote_or_engine_output(citation: Citation) -> None:
    answer = Answer(
        question="What is planned?",
        language="en",
        facts=[Claim(text="The planned mud weight is 13.2 ppg.", citations=[citation])],
        evidence=[citation],
        provider_key="stub",
        retrieval_mode="hybrid",
    )
    with pytest.raises(ValueError, match="number absent"):
        answer.validate_integrity()


def test_engine_output_can_ground_a_derived_number(citation: Citation) -> None:
    answer = Answer(
        question="What is the calculated capacity?",
        language="en",
        facts=[Claim(text="The calculated capacity is 2.4 bbl.", citations=[citation])],
        calculations=[
            CalculationRecord(
                engine_key="wellbore.capacity",
                engine_version="1.0.0",
                inputs={"diameter": 8.5},
                outputs={"capacity": 2.4, "unit": "bbl"},
                unit_system="oilfield",
            )
        ],
        evidence=[citation],
        provider_key="stub",
        retrieval_mode="hybrid",
    )
    answer.validate_integrity()


def test_conflict_requires_two_source_positions(citation: Citation) -> None:
    with pytest.raises(ValidationError, match="at least 2 items"):
        Conflict(topic="mud weight", positions=[Claim(text="12.5 ppg", citations=[citation])])


def test_language_tag_and_unknown_reason_are_constrained(citation: Citation) -> None:
    with pytest.raises(ValidationError, match="BCP-47"):
        Answer(question="Q", language="not a language", provider_key="stub", retrieval_mode="hybrid")
    with pytest.raises(ValidationError):
        Unknown(question_part="mud weight", reason="maybe")  # type: ignore[arg-type]


def test_conflict_positions_must_be_cited(citation: Citation) -> None:
    another = citation.model_copy(update={"document_id": "doc-2", "chunk_id": "chunk-2", "quote": "13.0 ppg"})
    answer = Answer(
        question="Compare mud weight",
        language="en",
        evidence=[citation, another],
        conflicts=[
            Conflict(
                topic="mud weight",
                positions=[
                    Claim(text="One source states 12.5 ppg.", citations=[citation]),
                    Claim(text="Another source states 13.0 ppg.", citations=[another]),
                ],
            )
        ],
        provider_key="stub",
        retrieval_mode="hybrid",
    )
    answer.validate_integrity()
