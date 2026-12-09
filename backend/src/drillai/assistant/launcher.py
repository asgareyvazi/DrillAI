"""Single entry point that serves the API and the built web UI from one local process."""

from __future__ import annotations

import argparse
import threading
import webbrowser
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from drillai.api.assistant_app import create_assistant_app
from drillai.assistant.settings import AssistantSettings


def _safe_static_file(dist: Path, requested: str) -> Path | None:
    """Return a built UI file only when it resolves inside dist (blocks ../ traversal)."""
    root = dist.resolve()
    candidate = (root / requested).resolve()
    if candidate != root and root not in candidate.parents:
        return None
    return candidate if candidate.is_file() else None


def mount_frontend(app: FastAPI, dist: Path) -> None:
    if not dist.is_dir():
        return
    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str) -> FileResponse:
        candidate = _safe_static_file(dist, full_path) if full_path else None
        return FileResponse(candidate or dist / "index.html")


def build() -> tuple[FastAPI, AssistantSettings]:
    settings = AssistantSettings()
    app = create_assistant_app(settings)
    mount_frontend(app, Path(__file__).resolve().parents[4] / "frontend" / "dist")
    return app, settings


def main() -> None:
    parser = argparse.ArgumentParser(description="Run DrillAI locally")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    app, settings = build()
    url = f"http://{settings.host}:{settings.port}/assistant"
    if not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"DrillAI is running at {url}")
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="info")


if __name__ == "__main__":
    main()
