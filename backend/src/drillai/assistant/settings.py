"""Configuration for the lightweight, local-first assistant profile."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AssistantSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="DRILLAI_ASSISTANT_",
        env_file=(".env.assistant", "../.env.assistant"),
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "DrillAI"
    data_dir: Path = Field(default=Path(".data/assistant"))
    host: str = "127.0.0.1"
    port: int = Field(default=8765, ge=1024, le=65535)
    max_upload_bytes: int = Field(default=64 * 1024 * 1024, ge=1024)
    chunk_chars: int = Field(default=1200, ge=400, le=4000)
    chunk_overlap_chars: int = Field(default=150, ge=0, le=500)
    retrieval_top_k: int = Field(default=8, ge=1, le=20)
    history_turns: int = Field(default=4, ge=0, le=10)
    history_chars: int = Field(default=1200, ge=200, le=4000)

    # Local Ollama is the safe default. Cloud requires both cloud_enabled and per-request consent.
    provider: Literal["ollama", "openai_compatible", "extractive"] = "ollama"
    base_url: str = "http://127.0.0.1:11434/v1"
    model: str = "qwen2.5:7b-instruct-q4_K_M"
    api_key: str = Field(default="", repr=False)
    timeout_seconds: float = Field(default=120.0, ge=5.0, le=600.0)
    cloud_enabled: bool = False
    cloud_base_url: str = ""
    cloud_model: str = ""
    cloud_api_key: str = Field(default="", repr=False)

    @field_validator("data_dir", mode="after")
    @classmethod
    def normalise_data_dir(cls, value: Path) -> Path:
        return value.expanduser().resolve()

    @property
    def database_path(self) -> Path:
        return self.data_dir / "library.sqlite3"

    @property
    def is_local_endpoint(self) -> bool:
        url = self.base_url.lower()
        return any(host in url for host in ("127.0.0.1", "localhost", "[::1]"))
