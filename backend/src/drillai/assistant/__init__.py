"""Standalone contracts and local corpus capabilities for the document-grounded assistant."""

from drillai.assistant.ask import ask
from drillai.assistant.contracts import Answer, CalculationRecord, Citation, Claim, Conflict, Unknown
from drillai.assistant.corpus import (
    DOC_TYPE_RULES,
    DocumentSummary,
    IngestResult,
    classify_doc_type,
    corpus_org_id,
    corpus_scope_key,
    detect_language,
    ingest_file,
    list_corpus,
    remove_document,
)

__all__ = [
    "DOC_TYPE_RULES",
    "Answer",
    "CalculationRecord",
    "Citation",
    "Claim",
    "Conflict",
    "DocumentSummary",
    "IngestResult",
    "Unknown",
    "ask",
    "classify_doc_type",
    "corpus_org_id",
    "corpus_scope_key",
    "detect_language",
    "ingest_file",
    "list_corpus",
    "remove_document",
]
