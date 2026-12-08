"""Typed, verifiable answer contracts for DrillAI's document-grounded assistant."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from drillai.ai.guardrails import ground_numbers


class Citation(BaseModel):
    """A verbatim span from stored document text."""

    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(min_length=1)
    chunk_id: str = Field(min_length=1)
    page_number: int | None = Field(default=None, ge=1)
    quote: str = Field(min_length=1, max_length=500)
    source_locator: str = Field(min_length=1)
    char_start: int | None = Field(default=None, ge=0)
    char_end: int | None = Field(default=None, ge=0)
    score: float | None = None

    @field_validator("char_end")
    @classmethod
    def end_not_before_start(cls, value: int | None, info: Any) -> int | None:
        start = info.data.get("char_start")
        if value is not None and start is not None and value < start:
            raise ValueError("char_end must be greater than or equal to char_start")
        return value


class Claim(BaseModel):
    """One sentence-sized assertion with at least one source citation."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1)
    citations: list[Citation] = Field(min_length=1)


class CalculationRecord(BaseModel):
    """Deterministic engine provenance for derived engineering values."""

    model_config = ConfigDict(extra="forbid")

    engine_key: str = Field(min_length=1)
    engine_version: str = Field(min_length=1)
    inputs: dict[str, Any]
    outputs: dict[str, Any]
    unit_system: str = Field(min_length=1)
    engine_run_id: str | None = None
    input_citations: list[Citation] = Field(default_factory=list)


class Conflict(BaseModel):
    """Two or more source-supported positions that cannot be reconciled."""

    model_config = ConfigDict(extra="forbid")

    topic: str = Field(min_length=1)
    positions: list[Claim] = Field(min_length=2)


class Unknown(BaseModel):
    """An explicit gap instead of an unsupported answer."""

    model_config = ConfigDict(extra="forbid")

    question_part: str = Field(min_length=1)
    reason: Literal[
        "not_in_corpus",
        "ambiguous",
        "conflicting_sources",
        "requires_operational_data",
        "engine_unavailable",
        "unsupported_claim",
    ]


_BCP47_RE = re.compile(r"^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$")


class Answer(BaseModel):
    """Structured response whose claims are cited and whose numbers are grounded."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1)
    language: str = Field(min_length=2)
    facts: list[Claim] = Field(default_factory=list)
    calculations: list[CalculationRecord] = Field(default_factory=list)
    evidence: list[Citation] = Field(default_factory=list)
    inference: list[Claim] = Field(default_factory=list)
    recommendation: list[Claim] = Field(default_factory=list)
    unknown: list[Unknown] = Field(default_factory=list)
    conflicts: list[Conflict] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    provider_key: str = Field(min_length=1)
    retrieval_mode: str = Field(min_length=1)

    @field_validator("language")
    @classmethod
    def valid_bcp47_language(cls, value: str) -> str:
        if not _BCP47_RE.fullmatch(value):
            raise ValueError("language must be a BCP-47 language tag")
        return value

    def validate_integrity(self) -> None:
        """Reject unsupported claims, unlisted citations, and ungrounded prose numbers."""
        evidence = self.evidence
        claims = [*self.facts, *self.inference, *self.recommendation]
        claims.extend(position for conflict in self.conflicts for position in conflict.positions)

        for claim in claims:
            if not claim.citations:
                raise ValueError("every claim must have at least one citation")
            missing = [citation for citation in claim.citations if citation not in evidence]
            if missing:
                raise ValueError("claim citation is absent from answer evidence")

        for conflict in self.conflicts:
            if len(conflict.positions) < 2:
                raise ValueError("a conflict must contain at least two positions")

        context: dict[str, Any] = {
            "quotes": [citation.quote for citation in self.evidence],
            "calculation_outputs": [calculation.outputs for calculation in self.calculations],
        }
        prose = [claim.text for claim in claims]
        report = ground_numbers(prose, context, allow_structural_constants=False)
        if report.blocked:
            raise ValueError("claim prose includes a number absent from cited evidence and calculations")
