"""HTTP contract for the standalone DrillAI assistant."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from drillai.assistant.service import AssistantService, UnsupportedDocument

router = APIRouter(prefix="/assistant", tags=["assistant"])


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=8000)
    conversation_id: str | None = None
    document_ids: list[str] | None = None
    use_cloud: bool = False


class EngineRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    inputs: dict[str, Any]


def service(request: Request) -> AssistantService:
    return request.app.state.assistant


def _event(kind: str, **payload: Any) -> bytes:
    """Encode one bounded NDJSON event; JSON escaping prevents framing injection."""
    return (json.dumps({"type": kind, **payload}, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


@router.get("/health")
async def health(request: Request) -> dict[str, Any]:
    app = service(request)
    return {
        "status": "ok",
        "profile": "assistant",
        "provider": app.settings.provider,
        "model": app.settings.model,
        "local_endpoint": app.settings.is_local_endpoint,
        "cloud_enabled": app.settings.cloud_enabled,
        "document_count": len(app.store.list_documents()),
    }


@router.get("/documents")
async def documents(request: Request) -> list[dict[str, object]]:
    return service(request).store.list_documents()


@router.post("/documents", status_code=201)
async def upload_document(request: Request, file: Annotated[UploadFile, File()]) -> dict[str, object]:
    raw = await file.read()
    try:
        document, created = await service(request).ingest(file.filename or "", raw)
    except UnsupportedDocument as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"document": document, "created": created}


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(request: Request, document_id: str) -> None:
    if not service(request).store.delete_document(document_id):
        raise HTTPException(status_code=404, detail="document not found")


@router.post("/ask")
async def ask(request: Request, body: AskRequest) -> dict[str, Any]:
    try:
        return await service(request).ask(**body.model_dump())
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/ask/stream")
async def ask_stream(request: Request, body: AskRequest) -> StreamingResponse:
    """Stream progress and then one citation-validated answer.

    Provider tokens are deliberately not exposed before validation: a model may finish without valid
    citations, in which case the service replaces its output with the evidence refusal. This keeps
    the UI responsive without briefly showing unverified engineering claims.
    """
    app = service(request)

    async def events() -> AsyncIterator[bytes]:
        yield _event("status", stage="retrieval", message="Searching the selected documents...")
        try:
            result = await app.ask(**body.model_dump())
        except PermissionError as exc:
            yield _event("error", status=403, message=str(exc))
            return
        except RuntimeError as exc:
            yield _event("error", status=503, message=str(exc))
            return
        except ValueError as exc:
            yield _event("error", status=422, message=str(exc))
            return
        yield _event("answer", **result)

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.get("/conversations")
async def conversations(request: Request) -> list[dict[str, object]]:
    return service(request).store.list_conversations()


@router.get("/conversations/{conversation_id}/messages")
async def messages(request: Request, conversation_id: str) -> list[dict[str, object]]:
    return service(request).store.messages(conversation_id)


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(request: Request, conversation_id: str) -> None:
    if not service(request).store.delete_conversation(conversation_id):
        raise HTTPException(status_code=404, detail="conversation not found")


@router.get("/engines")
async def engines() -> list[dict[str, Any]]:
    return AssistantService.engines()


@router.post("/engines/{engine_key}/run")
async def run_engine(engine_key: str, body: EngineRequest) -> dict[str, Any]:
    try:
        return AssistantService.run_engine(engine_key, body.inputs)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
