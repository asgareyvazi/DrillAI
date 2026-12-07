"""Small dependency-inversion ports for capabilities shared across core packages.

The standalone assistant and ingestion/AI layers depend on these stable contracts rather than
transport, security, or observability implementations. The API installs its real adapters during
application setup; direct library use has quiet no-op tracing and fail-closed authorization.
"""

from __future__ import annotations

import contextlib
import enum
from collections.abc import Iterator
from typing import Any, Protocol

from drillai.core.errors import PermissionDenied


class ActionLevel(enum.StrEnum):
    """Stable action-level vocabulary shared by the core and its API adapter."""

    OBSERVE = "L0"
    ADVISE = "L1"
    DRAFT = "L2"
    PROPOSE = "L3"
    EXECUTE_WITH_APPROVAL = "L4"
    AUTHORIZED_AUTOMATION = "L5"

    @property
    def rank(self) -> int:
        return int(self.value[1:])


class PrincipalPort(Protocol):
    """Identity fields consumed by the tool audit record."""

    id: str
    role_keys: tuple[str, ...]


class SpanPort(Protocol):
    """The span operations used by core packages."""

    trace: Any

    def set_attributes(self, attributes: dict[str, Any]) -> None: ...

    def record_error(self, error: Any) -> None: ...


class TracingPort(Protocol):
    """Minimal tracing/metrics interface required by reusable core code."""

    def span(
        self, name: str, *, kind: str = "internal", attributes: dict[str, Any] | None = None
    ) -> Any: ...

    def metrics(self) -> Any: ...

    def current_trace(self) -> Any: ...


class AuthorizationPort(Protocol):
    """Authorization and action registration supplied by an embedding application."""

    def authorize(self, principal: Any, action_key: str, **kwargs: Any) -> ActionLevel: ...

    def register_action(self, key: str, level: ActionLevel, description: str, **kwargs: Any) -> Any: ...


class _NoopSpan:
    trace = type("Trace", (), {"trace_id": ""})()

    def set_attributes(self, attributes: dict[str, Any]) -> None:
        del attributes

    def record_error(self, error: Any) -> None:
        del error


class _NoopCounter:
    def inc(self, amount: float = 1.0, **labels: str) -> None:
        del amount, labels


class _NoopHistogram:
    def observe(self, value: float, **labels: str) -> None:
        del value, labels


class _NoopMetrics:
    def counter(self, name: str, description: str = "") -> _NoopCounter:
        del name, description
        return _NoopCounter()

    def histogram(self, name: str, description: str = "") -> _NoopHistogram:
        del name, description
        return _NoopHistogram()


class _NoopTracing:
    @contextlib.contextmanager
    def span(
        self, name: str, *, kind: str = "internal", attributes: dict[str, Any] | None = None
    ) -> Iterator[_NoopSpan]:
        del name, kind, attributes
        yield _NoopSpan()

    def metrics(self) -> _NoopMetrics:
        return _NoopMetrics()

    def current_trace(self) -> None:
        return None


class _NoopAuthorization:
    def authorize(self, principal: Any, action_key: str, **kwargs: Any) -> ActionLevel:
        del principal, kwargs
        raise PermissionDenied(f"authorization adapter is not installed for {action_key!r}")

    def register_action(self, key: str, level: ActionLevel, description: str, **kwargs: Any) -> None:
        del key, level, description, kwargs


_tracing_port: TracingPort = _NoopTracing()
_authorization_port: AuthorizationPort = _NoopAuthorization()


def get_tracing_port() -> TracingPort:
    return _tracing_port


def set_tracing_port(port: TracingPort) -> None:
    global _tracing_port
    _tracing_port = port


def get_authorization_port() -> AuthorizationPort:
    return _authorization_port


def set_authorization_port(port: AuthorizationPort) -> None:
    global _authorization_port
    _authorization_port = port


def gen_ai_attributes(
    *,
    operation: str,
    provider: str | None = None,
    model: str | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    finish_reasons: list[str] | None = None,
    tool_name: str | None = None,
    agent_name: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the GenAI span attributes without depending on an exporter."""
    attributes: dict[str, Any] = {"gen_ai.operation.name": operation}
    if provider:
        attributes["gen_ai.provider.name"] = provider
    if model:
        attributes["gen_ai.request.model"] = model
        attributes["gen_ai.response.model"] = model
    if input_tokens is not None:
        attributes["gen_ai.usage.input_tokens"] = input_tokens
    if output_tokens is not None:
        attributes["gen_ai.usage.output_tokens"] = output_tokens
    if finish_reasons:
        attributes["gen_ai.response.finish_reasons"] = finish_reasons
    if tool_name:
        attributes["gen_ai.tool.name"] = tool_name
    if agent_name:
        attributes["gen_ai.agent.name"] = agent_name
    attributes.update(extra or {})
    return attributes
