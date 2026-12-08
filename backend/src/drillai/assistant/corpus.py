"""Local corpus operations that delegate extraction and persistence to the core pipeline."""

from __future__ import annotations

import asyncio
import hashlib
import mimetypes
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from drillai.core.config import get_settings
from drillai.db.models import Document, DocumentChunk, DocumentPage, Organization
from drillai.ingestion.pipeline import IngestionPipeline
from drillai.ingestion.storage import BlobStore, blob_store_from_settings, compute_sha256

DocType = Literal["ddr", "program", "procedure", "standard", "handbook", "unknown"]

# Each value is an auditable collection of phrase signals. Structure signals are evaluated
# separately below and contribute a bounded part of the same confidence score. Persian wording is
# deliberately included rather than inferred through translation.
DOC_TYPE_RULES: dict[str, dict[str, tuple[str, ...]]] = {
    "ddr": {
        "keywords_en": ("24 hr summary", "24-hour summary", "depth at 06:00", "daily drilling report"),
        "keywords_fa": ("گزارش روزانه حفاری", "خلاصه ۲۴ ساعته", "عمق در ساعت ۰۶:۰۰"),
    },
    "program": {
        "keywords_en": ("mud weight window", "casing program", "hole section", "drilling program"),
        "keywords_fa": ("وزن گل", "عمق", "مقطع چاه", "برنامه حفاری"),
    },
    "procedure": {
        "keywords_en": ("hold point", "responsible", "procedure", "step "),
        "keywords_fa": ("نقطه توقف", "مسئول", "روش اجرایی", "گام "),
    },
    "standard": {
        "keywords_en": ("shall", "standard", "limit", "clause"),
        "keywords_fa": ("باید", "استاندارد", "حد مجاز", "بند "),
    },
    "handbook": {
        "keywords_en": ("handbook", "chapter", "equation", "reference manual"),
        "keywords_fa": ("راهنما", "فصل", "معادله", "دستورالعمل مرجع"),
    },
}

_ARABIC_SCRIPT = re.compile(r"[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff]")
_NUMBERED_STEP = re.compile(r"(?m)^\s*(?:step\s+)?\d+[.)]\s+", re.IGNORECASE)
_NUMBERED_CLAUSE = re.compile(r"(?m)^\s*\d+(?:\.\d+){1,}\s+")


@dataclass(frozen=True)
class IngestResult:
    document_id: str
    sha256: str
    page_count: int
    chunk_count: int
    detected_language: str
    doc_type: DocType
    doc_type_confidence: float
    already_present: bool
    ocr_applied: bool
    warnings: list[str]


@dataclass(frozen=True)
class DocumentSummary:
    document_id: str
    title: str
    doc_type: DocType
    pages: int
    chunks: int
    language: str
    ingested_at: datetime


def detect_language(text: str, *, language_hint: str | None = None) -> str:
    letters = [character for character in text if character.isalpha()]
    if letters:
        share = sum(bool(_ARABIC_SCRIPT.fullmatch(character)) for character in letters) / len(letters)
        return "fa" if share > 0.3 else "en"
    if language_hint and language_hint.split("-", 1)[0].casefold() in {"fa", "en"}:
        return language_hint.split("-", 1)[0].casefold()
    return "und"


def classify_doc_type(text: str) -> tuple[DocType, float]:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    numbered_steps = len(_NUMBERED_STEP.findall(normalized))
    numbered_clauses = len(_NUMBERED_CLAUSE.findall(normalized))
    signals: dict[str, list[bool]] = {}
    for kind, rules in DOC_TYPE_RULES.items():
        hits = [phrase in normalized for phrase in (*rules["keywords_en"], *rules["keywords_fa"])]
        if kind == "procedure":
            hits.append(numbered_steps >= 2)
        elif kind == "standard":
            hits.append(numbered_clauses >= 2)
        elif kind == "handbook":
            hits.append(bool(re.search(r"(?m)^\s*chapter\s+\d+", normalized)) or "=" in normalized)
        elif kind == "ddr":
            hits.append(bool(re.search(r"\b(?:00|06|12|18):00\b", normalized)))
        elif kind == "program":
            hits.append(bool(re.search(r"\b\d+(?:\s+\d+)?\s*(?:1/4|1/2)?\s*in\b", normalized)))
        signals[kind] = hits
    ranked = sorted(
        ((sum(hits) / min(3, len(hits)), kind) for kind, hits in signals.items()),
        reverse=True,
    )
    confidence, kind = ranked[0]
    if confidence < 0.6 or (len(ranked) > 1 and confidence == ranked[1][0]):
        return "unknown", round(confidence, 3)
    return kind, round(min(1.0, confidence), 3)  # type: ignore[return-value]


def corpus_scope_key(corpus_id: str) -> str:
    """Map a user corpus name to a collision-resistant, non-operational project scope token."""
    return "asst_" + hashlib.sha256(corpus_id.encode("utf-8")).hexdigest()[:59]


def _text_from_parsed(parsed: object | None) -> str:
    if parsed is None:
        return ""
    return "\n".join(page.text for page in getattr(parsed, "pages", []))


async def _organization_id(session: AsyncSession) -> str:
    configured = session.info.get("drillai_assistant_org_id")
    if isinstance(configured, str) and configured:
        return configured
    organization = (
        await session.execute(select(Organization).where(Organization.slug == "drillai-local-corpus"))
    ).scalar_one_or_none()
    if organization is None:
        organization = Organization(
            slug="drillai-local-corpus",
            name="DrillAI Local Corpus",
            kind="operator",
            default_locale="en",
        )
        session.add(organization)
        await session.flush()
    return organization.id


def _blob_store(session: AsyncSession) -> BlobStore:
    configured = session.info.get("drillai_assistant_blob_store")
    if configured is not None:
        return configured
    return blob_store_from_settings(get_settings())


def _ocr_provider(session: AsyncSession):
    if "drillai_assistant_ocr_provider" in session.info:
        return session.info["drillai_assistant_ocr_provider"]
    settings = get_settings()
    if not settings.ocr_enabled:
        return None
    from drillai.ingestion.ocr import TesseractOcrProvider

    return TesseractOcrProvider(
        languages=settings.ocr_languages,
        executable=settings.ocr_executable,
        timeout_seconds=settings.ocr_timeout_seconds,
        max_concurrency=settings.ocr_max_concurrency,
        process_isolation=settings.ocr_process_isolation,
    )


async def ingest_file(
    session: AsyncSession,
    path: Path,
    *,
    corpus_id: str,
    title: str | None = None,
    language_hint: str | None = None,
) -> IngestResult:
    """Ingest a local document once, deduplicated by content within its corpus.

    Corpus identity uses the existing project scope (`Document.project_id`) so no schema migration,
    operational-data model, or cross-corpus lookup is introduced.
    """
    if not corpus_id or not corpus_id.strip() or len(corpus_id) > 64:
        raise ValueError("corpus_id must contain 1 to 64 non-whitespace characters")
    source_path = Path(path)
    data = await asyncio.to_thread(source_path.read_bytes)
    digest = compute_sha256(data)
    org_id = await _organization_id(session)
    existing = (
        await session.execute(
            select(Document).where(
                Document.org_id == org_id,
                Document.project_id == corpus_scope_key(corpus_id),
                Document.checksum == digest,
                Document.attributes["assistant_corpus_id"].as_string() == corpus_id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        chunk_count = await session.scalar(
            select(func.count()).select_from(DocumentChunk).where(DocumentChunk.document_id == existing.id)
        )
        summary = existing.extraction_summary or {}
        return IngestResult(
            document_id=existing.id,
            sha256=digest,
            page_count=existing.page_count,
            chunk_count=int(chunk_count or 0),
            detected_language=existing.language or "und",
            doc_type=(existing.doc_type if existing.doc_type in DOC_TYPE_RULES else "unknown"),  # type: ignore[arg-type]
            doc_type_confidence=float(existing.attributes.get("assistant_doc_type_confidence", 0.0)),
            already_present=True,
            ocr_applied=bool((summary.get("ocr") or {}).get("ocr_applied_pages")),
            warnings=list(existing.attributes.get("assistant_warnings", [])),
        )

    content_type = mimetypes.guess_type(source_path.name)[0] or "application/octet-stream"
    settings = get_settings()
    pipeline = IngestionPipeline(
        session,
        _blob_store(session),
        org_id=org_id,
        ocr_provider=_ocr_provider(session),
        ocr_max_pages=settings.ocr_max_pages,
        ocr_dpi=settings.ocr_dpi,
        ocr_max_page_pixels=settings.ocr_max_page_pixels,
    )
    outcome = await pipeline.ingest(
        data,
        filename=source_path.name,
        content_type=content_type,
        project_id=corpus_scope_key(corpus_id),
        doc_type="other",
        title=title or source_path.name,
        trigger="assistant_local_corpus",
    )
    document = outcome.document
    if document is None:  # pragma: no cover - successful pipeline contract
        raise RuntimeError("ingestion completed without a document")

    extracted_text = _text_from_parsed(outcome.parsed)
    detected_language = detect_language(extracted_text, language_hint=language_hint)
    doc_type, confidence = classify_doc_type(extracted_text)
    if doc_type == "unknown" and document.doc_type in DOC_TYPE_RULES:
        # Keep a clear signal only when the parser's existing filename fallback is itself specific.
        doc_type = document.doc_type  # type: ignore[assignment]
        confidence = max(confidence, 0.6)
    document.doc_type = doc_type
    document.language = detected_language
    document.attributes = {
        **(document.attributes or {}),
        "assistant_corpus_id": corpus_id,
        "assistant_local_corpus": True,
        "assistant_doc_type_confidence": confidence,
        "assistant_warnings": list(outcome.job.warnings or []),
    }
    await session.execute(
        update(DocumentChunk).where(DocumentChunk.document_id == document.id).values(doc_type=doc_type)
    )
    pages = await session.execute(
        select(DocumentPage.ocr_applied).where(DocumentPage.document_id == document.id)
    )
    ocr_applied = any(pages.scalars().all())
    warnings = list(outcome.job.warnings or [])
    if document.ocr_required and not ocr_applied:
        warning = "OCR was unavailable; scanned pages were stored without recognized text."
        if warning not in warnings:
            warnings.append(warning)
    document.attributes["assistant_warnings"] = warnings
    await session.flush()
    chunk_count = await session.scalar(
        select(func.count()).select_from(DocumentChunk).where(DocumentChunk.document_id == document.id)
    )
    return IngestResult(
        document_id=document.id,
        sha256=digest,
        page_count=document.page_count,
        chunk_count=int(chunk_count or 0),
        detected_language=detected_language,
        doc_type=doc_type,
        doc_type_confidence=confidence,
        already_present=outcome.reused_existing,
        ocr_applied=ocr_applied,
        warnings=warnings,
    )


async def list_corpus(session: AsyncSession, corpus_id: str) -> list[DocumentSummary]:
    org_id = await _organization_id(session)
    rows = await session.execute(
        select(Document, func.count(DocumentChunk.id))
        .outerjoin(DocumentChunk, DocumentChunk.document_id == Document.id)
        .where(
            Document.org_id == org_id,
            Document.project_id == corpus_scope_key(corpus_id),
            Document.attributes["assistant_corpus_id"].as_string() == corpus_id,
        )
        .group_by(Document.id)
        .order_by(Document.created_at, Document.id)
    )
    summaries: list[DocumentSummary] = []
    for document, chunks in rows.all():
        dtype = document.doc_type if document.doc_type in DOC_TYPE_RULES else "unknown"
        summaries.append(
            DocumentSummary(
                document_id=document.id,
                title=document.title,
                doc_type=dtype,  # type: ignore[arg-type]
                pages=document.page_count,
                chunks=int(chunks),
                language=document.language or "und",
                ingested_at=document.created_at,
            )
        )
    return summaries


async def remove_document(session: AsyncSession, document_id: str) -> bool:
    """Remove a locally ingested document and its retrieval chunks."""
    org_id = await _organization_id(session)
    document = (
        await session.execute(
            select(Document).where(
                Document.id == document_id,
                Document.org_id == org_id,
                Document.attributes["assistant_local_corpus"].as_boolean().is_(True),
            )
        )
    ).scalar_one_or_none()
    if document is None:
        return False
    await session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
    await session.delete(document)
    await session.flush()
    return True
