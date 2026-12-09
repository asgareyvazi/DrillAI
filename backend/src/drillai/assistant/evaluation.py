"""Offline evaluation harness for the standalone DrillAI assistant.

What this measures, and why it is trustworthy in CI:

* Retrieval grounding (recall@1, recall@3, MRR) over a labelled English drilling corpus.
  This reads only ``AssistantStore.search`` (BM25), so it is fully deterministic and needs no
  language model. It answers the question that actually decides answer quality: when a fact lives
  in one document, does retrieval rank that document near the top?

* Structural safety invariants over the end-to-end ``AssistantService.ask`` path: an answer built
  from sources must carry at least one citation, and a refusal must carry none. These hold for any
  provider and are cheap to gate.

What this deliberately does NOT gate offline: refusal discipline (refusing when the sources do not
support the question). The deterministic ``extractive`` provider always emits the top excerpts, so
it cannot refuse on weak evidence; only a real instruction-following model can. The dataset carries
labelled ``refuse`` items and the CLI scores them, but that number is meaningful only against a real
endpoint (``--provider ollama`` or ``--cloud``), not in the offline gate.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from drillai.assistant.service import REFUSAL, AssistantService
from drillai.assistant.settings import AssistantSettings

# evaluation.py -> assistant -> drillai -> src -> backend
DATA_ROOT = Path(__file__).resolve().parents[4] / "tests" / "assistant" / "eval"


@dataclass(frozen=True)
class EvalItem:
    id: str
    question: str
    expected: str  # "answer" or "refuse"
    gold_doc: str | None = None


def load_items(path: Path) -> list[EvalItem]:
    items: list[EvalItem] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        row = json.loads(text)
        expected = row["expected"]
        if expected not in {"answer", "refuse"}:
            raise ValueError(f"item {row.get('id')!r}: expected must be 'answer' or 'refuse'")
        if expected == "answer" and not row.get("gold_doc"):
            raise ValueError(f"item {row.get('id')!r}: an 'answer' item needs a gold_doc")
        items.append(
            EvalItem(id=row["id"], question=row["question"], expected=expected, gold_doc=row.get("gold_doc"))
        )
    return items


def load_corpus(service: AssistantService, corpus_dir: Path, settings: AssistantSettings) -> int:
    """Ingest every .txt document in the corpus directory. Returns the document count."""
    count = 0
    for path in sorted(Path(corpus_dir).glob("*.txt")):
        raw = path.read_bytes()
        service.store.add_document(
            filename=path.name,
            media_type="text/plain",
            raw=raw,
            pages=[raw.decode("utf-8")],
            chunk_chars=settings.chunk_chars,
            overlap=settings.chunk_overlap_chars,
        )
        count += 1
    return count


def grounding(service: AssistantService, items: list[EvalItem], *, top_k: int) -> dict[str, Any]:
    answer_items = [item for item in items if item.expected == "answer" and item.gold_doc]
    ranks: list[int | None] = []
    per_item: list[dict[str, Any]] = []
    for item in answer_items:
        hits = service.store.search(item.question, top_k=top_k)
        docs = [hit.filename for hit in hits]
        rank = docs.index(item.gold_doc) + 1 if item.gold_doc in docs else None
        ranks.append(rank)
        per_item.append({"id": item.id, "gold_doc": item.gold_doc, "rank": rank, "retrieved": docs[:top_k]})
    total = max(len(answer_items), 1)
    recall_at_1 = sum(1 for r in ranks if r == 1) / total
    recall_at_3 = sum(1 for r in ranks if r is not None and r <= 3) / total
    mrr = sum((1.0 / r) if r else 0.0 for r in ranks) / total
    missed = [entry["id"] for entry in per_item if entry["rank"] is None]
    return {
        "answer_items": len(answer_items),
        "top_k": top_k,
        "recall_at_1": round(recall_at_1, 4),
        "recall_at_3": round(recall_at_3, 4),
        "mrr": round(mrr, 4),
        "missed_ids": missed,
        "per_item": per_item,
    }


async def end_to_end(service: AssistantService, items: list[EvalItem], *, use_cloud: bool) -> dict[str, Any]:
    answers_without_citation: list[str] = []
    refusals_with_citation: list[str] = []
    classified_ok = 0
    refuse_items = 0
    refuse_correct = 0
    for item in items:
        out = await service.ask(
            question=item.question, conversation_id=None, document_ids=None, use_cloud=use_cloud
        )
        message = out["message"]
        content = str(message["content"]).strip()
        citations = message["citations"]
        predicted = "refuse" if content == REFUSAL else "answer"
        if predicted == "answer" and not citations:
            answers_without_citation.append(item.id)
        if predicted == "refuse" and citations:
            refusals_with_citation.append(item.id)
        if predicted == item.expected:
            classified_ok += 1
        if item.expected == "refuse":
            refuse_items += 1
            if predicted == "refuse":
                refuse_correct += 1
    total = max(len(items), 1)
    return {
        "items": len(items),
        "classification_accuracy": round(classified_ok / total, 4),
        "refuse_items": refuse_items,
        "refusal_recall": round(refuse_correct / max(refuse_items, 1), 4),
        "answers_without_citation": answers_without_citation,
        "refusals_with_citation": refusals_with_citation,
    }


async def run(
    *,
    data_root: Path,
    settings: AssistantSettings,
    use_cloud: bool = False,
) -> dict[str, Any]:
    service = AssistantService(settings)
    documents = load_corpus(service, data_root / "corpus", settings)
    items = load_items(data_root / "questions.jsonl")
    report = {
        "documents": documents,
        "total_items": len(items),
        "provider": settings.provider if not use_cloud else "cloud",
        "grounding": grounding(service, items, top_k=settings.retrieval_top_k),
        "end_to_end": await end_to_end(service, items, use_cloud=use_cloud),
    }
    return report


def to_markdown(report: dict[str, Any]) -> str:
    grounding_report = report["grounding"]
    end = report["end_to_end"]
    lines = [
        "# DrillAI assistant evaluation",
        "",
        f"- Provider: `{report['provider']}`",
        f"- Documents: {report['documents']}",
        f"- Items: {report['total_items']} ({grounding_report['answer_items']} answerable, "
        f"{end['refuse_items']} refuse)",
        "",
        "## Retrieval grounding (deterministic, model-free)",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| recall@1 | {grounding_report['recall_at_1']:.3f} |",
        f"| recall@3 | {grounding_report['recall_at_3']:.3f} |",
        f"| MRR | {grounding_report['mrr']:.3f} |",
        "",
        "## End-to-end invariants",
        "",
        f"- Classification accuracy: {end['classification_accuracy']:.3f} "
        "(refusal depends on the model; not meaningful for the extractive provider)",
        f"- Refusal recall: {end['refusal_recall']:.3f}",
        f"- Answers missing a citation: {len(end['answers_without_citation'])}",
        f"- Refusals carrying a citation: {len(end['refusals_with_citation'])}",
    ]
    if grounding_report["missed_ids"]:
        lines += [
            "",
            f"Retrieval missed (gold doc not in top {grounding_report['top_k']}): "
            + ", ".join(grounding_report["missed_ids"]),
        ]
    return "\n".join(lines) + "\n"


def _build_settings(args: argparse.Namespace) -> AssistantSettings:
    overrides: dict[str, Any] = {"data_dir": Path(args.data_dir)}
    if args.provider:
        overrides["provider"] = args.provider
    if args.base_url:
        overrides["base_url"] = args.base_url
    if args.model:
        overrides["model"] = args.model
    if args.cloud:
        overrides["cloud_enabled"] = True
    return AssistantSettings(**overrides)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate the DrillAI assistant retrieval and answer contract.")
    parser.add_argument("--data-root", default=str(DATA_ROOT), help="directory holding corpus/ and questions.jsonl")
    parser.add_argument("--data-dir", default=".data/eval", help="scratch directory for the evaluation SQLite store")
    parser.add_argument("--provider", default="extractive", help="extractive (offline), ollama, or openai_compatible")
    parser.add_argument("--base-url", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--cloud", action="store_true", help="use the configured cloud endpoint (needs consent)")
    parser.add_argument("--json", action="store_true", help="print the raw JSON report instead of markdown")
    args = parser.parse_args(argv)

    settings = _build_settings(args)
    report = asyncio.run(run(data_root=Path(args.data_root), settings=settings, use_cloud=args.cloud))
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(to_markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
