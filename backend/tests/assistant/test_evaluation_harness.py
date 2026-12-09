"""The offline evaluation harness must load, run deterministically and meet retrieval gates.

These gates are intentionally conservative: they assert that BM25 ranks the one document holding a
fact near the top, and that the end-to-end answer contract never produces a cited-less answer or a
cited refusal. Refusal discipline itself is not gated here, because the deterministic extractive
provider cannot refuse; it is scored by the CLI against a real model.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from drillai.assistant.evaluation import grounding, load_corpus, load_items, run
from drillai.assistant.service import AssistantService
from drillai.assistant.settings import AssistantSettings

DATA_ROOT = Path(__file__).resolve().parent / "eval"


def _service(tmp_path) -> tuple[AssistantService, AssistantSettings]:
    settings = AssistantSettings(data_dir=tmp_path / "assistant", provider="extractive", cloud_enabled=False)
    return AssistantService(settings), settings


def test_dataset_is_well_formed() -> None:
    items = load_items(DATA_ROOT / "questions.jsonl")
    assert len(items) >= 30
    answer_items = [item for item in items if item.expected == "answer"]
    refuse_items = [item for item in items if item.expected == "refuse"]
    assert len(answer_items) >= 20
    assert len(refuse_items) >= 10
    corpus_files = {path.name for path in (DATA_ROOT / "corpus").glob("*.txt")}
    for item in answer_items:
        assert item.gold_doc in corpus_files, f"{item.id} points at a missing document {item.gold_doc!r}"


def test_retrieval_grounding_meets_the_gate(tmp_path) -> None:
    service, settings = _service(tmp_path)
    assert load_corpus(service, DATA_ROOT / "corpus", settings) >= 8
    items = load_items(DATA_ROOT / "questions.jsonl")
    report = grounding(service, items, top_k=settings.retrieval_top_k)
    # The document holding each fact must rank in the top three for almost every question,
    # and usually first. These bounds are a floor; the real numbers are recorded in CI.
    assert report["recall_at_3"] >= 0.85, report
    assert report["recall_at_1"] >= 0.60, report
    assert report["mrr"] >= 0.70, report


def test_end_to_end_answer_contract_holds(tmp_path) -> None:
    service, settings = _service(tmp_path)
    report = asyncio.run(run(data_root=DATA_ROOT, settings=settings, use_cloud=False))
    end = report["end_to_end"]
    # Structural safety invariants, true for any provider:
    assert end["answers_without_citation"] == [], end["answers_without_citation"]
    assert end["refusals_with_citation"] == [], end["refusals_with_citation"]
    assert report["documents"] >= 8
    assert report["total_items"] >= 30
