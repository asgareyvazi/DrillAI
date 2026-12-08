"""Lightweight ASGI application for the standalone Windows assistant profile."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from drillai.api.routers.assistant import router
from drillai.assistant.service import AssistantService
from drillai.assistant.settings import AssistantSettings


def create_assistant_app(settings: AssistantSettings | None = None) -> FastAPI:
    settings = settings or AssistantSettings()
    app = FastAPI(
        title="DrillAI Assistant API",
        version="1.0.0",
        description="Local-first cited drilling document assistant. Engineering calculations run only in deterministic engines.",
        docs_url="/api/v1/docs",
        openapi_url="/api/v1/openapi.json",
        redoc_url=None,
    )
    app.state.assistant = AssistantService(settings)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173", "http://127.0.0.1:8765"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(ValueError)
    async def validation_error(_: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    app.include_router(router, prefix="/api/v1")
    return app


app = create_assistant_app()
