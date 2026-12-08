"""Single entry point that serves the API and the built web UI from one local process."""

from __future__ import annotations

import argparse
import threading
import webbrowser
from pathlib import Path

import uvicorn
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from drillai.api.assistant_app import create_assistant_app
from drillai.assistant.settings import AssistantSettings


def build() -> tuple[object, AssistantSettings]:
    settings = AssistantSettings()
    app = create_assistant_app(settings)
    dist = Path(__file__).resolve().parents[4] / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa(full_path: str) -> FileResponse:
            candidate = dist / full_path
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(dist / "index.html")

    return app, settings


def main() -> None:
    parser = argparse.ArgumentParser(description="Run DrillAI locally")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    app, settings = build()
    url = f"http://{settings.host}:{settings.port}/"
    if not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"DrillAI is running at {url}")
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="info")


if __name__ == "__main__":
    main()
