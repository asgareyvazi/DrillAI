"""Standalone DrillAI document assistant.

This package is intentionally independent from the legacy operations platform. It owns a
small local SQLite library, deterministic retrieval and the LLM boundary used by the Windows MVP.
"""

from drillai.assistant.service import AssistantService
from drillai.assistant.settings import AssistantSettings

__all__ = ["AssistantService", "AssistantSettings"]
