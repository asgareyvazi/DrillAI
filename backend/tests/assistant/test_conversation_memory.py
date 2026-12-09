"""Recent turns must reach the model, bounded, and without replaying old citation markers."""

from __future__ import annotations

import asyncio

from drillai.assistant.service import REFUSAL, AssistantService
from drillai.assistant.settings import AssistantSettings


def _service(tmp_path, **overrides) -> AssistantService:
    return AssistantService(
        AssistantSettings(data_dir=tmp_path / "assistant", provider="extractive", **overrides)
    )


def _seed(service: AssistantService) -> None:
    service.store.add_document(
        filename="daily.txt",
        media_type="text/plain",
        raw=b"The 12.25 inch section reached 2450 m. Hole cleaning was adequate throughout.",
        pages=["The 12.25 inch section reached 2450 m. Hole cleaning was adequate throughout."],
        chunk_chars=1200,
        overlap=150,
    )


def _ask(service: AssistantService, question: str, conversation_id: str | None = None):
    return asyncio.run(
        service.ask(
            question=question,
            conversation_id=conversation_id,
            document_ids=None,
            use_cloud=False,
        )
    )


def test_history_reaches_the_provider_and_excludes_the_current_question(tmp_path, monkeypatch) -> None:
    service = _service(tmp_path)
    _seed(service)
    captured: list[list[dict[str, str]]] = []

    async def _capture(question, hits, *, use_cloud, history=None):  # noqa: ANN001, ARG001
        captured.append(list(history or []))
        return "Hole cleaning was adequate [1].", "stub-model", "local"

    first = _ask(service, "hole cleaning")
    monkeypatch.setattr(service, "_generate", _capture)
    _ask(service, "and the section depth", conversation_id=first["conversation_id"])

    history = captured[0]
    assert [turn["role"] for turn in history] == ["user", "assistant"]
    assert history[0]["content"] == "hole cleaning"
    assert all(turn["content"] != "and the section depth" for turn in history), (
        "the question being answered must not be duplicated into the history"
    )


def test_first_question_has_no_history(tmp_path, monkeypatch) -> None:
    service = _service(tmp_path)
    _seed(service)
    captured: list[list[dict[str, str]]] = []

    async def _capture(question, hits, *, use_cloud, history=None):  # noqa: ANN001, ARG001
        captured.append(list(history or []))
        return "Hole cleaning was adequate [1].", "stub-model", "local"

    monkeypatch.setattr(service, "_generate", _capture)
    _ask(service, "hole cleaning")
    assert captured == [[]]


def test_history_is_bounded_by_turns_and_characters(tmp_path, monkeypatch) -> None:
    service = _service(tmp_path, history_turns=1, history_chars=200)
    _seed(service)
    captured: list[list[dict[str, str]]] = []

    async def _capture(question, hits, *, use_cloud, history=None):  # noqa: ANN001, ARG001
        captured.append(list(history or []))
        return "Hole cleaning was adequate [1].", "stub-model", "local"

    conversation_id = _ask(service, "hole cleaning")["conversation_id"]
    _ask(service, "section depth", conversation_id=conversation_id)
    monkeypatch.setattr(service, "_generate", _capture)
    _ask(service, "mud weight", conversation_id=conversation_id)

    history = captured[0]
    assert len(history) <= 2, "history_turns=1 means at most one user/assistant pair"
    assert all(len(turn["content"]) <= 200 for turn in history)


def test_history_can_be_disabled(tmp_path, monkeypatch) -> None:
    service = _service(tmp_path, history_turns=0)
    _seed(service)
    captured: list[list[dict[str, str]]] = []

    async def _capture(question, hits, *, use_cloud, history=None):  # noqa: ANN001, ARG001
        captured.append(list(history or []))
        return "Hole cleaning was adequate [1].", "stub-model", "local"

    conversation_id = _ask(service, "hole cleaning")["conversation_id"]
    monkeypatch.setattr(service, "_generate", _capture)
    _ask(service, "and then", conversation_id=conversation_id)
    assert captured == [[]]


def test_refusals_are_not_replayed_as_context(tmp_path, monkeypatch) -> None:
    service = _service(tmp_path)
    _seed(service)
    captured: list[list[dict[str, str]]] = []

    async def _refuse(question, hits, *, use_cloud, history=None):  # noqa: ANN001, ARG001
        return REFUSAL, "stub-model", "local"

    async def _capture(question, hits, *, use_cloud, history=None):  # noqa: ANN001, ARG001
        captured.append(list(history or []))
        return "Hole cleaning was adequate [1].", "stub-model", "local"

    monkeypatch.setattr(service, "_generate", _refuse)
    conversation_id = _ask(service, "hole cleaning")["conversation_id"]
    monkeypatch.setattr(service, "_generate", _capture)
    _ask(service, "section depth", conversation_id=conversation_id)

    assert all(turn["content"] != REFUSAL for turn in captured[0])
