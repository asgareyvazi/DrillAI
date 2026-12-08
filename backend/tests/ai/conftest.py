"""Install the same authorization service for direct AI-layer tests as the API installs at startup."""

from __future__ import annotations

from collections.abc import Iterator

import pytest


@pytest.fixture(scope="session", autouse=True)
def install_security_authorization_port() -> Iterator[None]:
    from drillai.core.ports import ActionLevel as CoreActionLevel
    from drillai.core.ports import get_authorization_port, set_authorization_port
    from drillai.security.actions import ActionLevel as SecurityActionLevel
    from drillai.security.actions import authorize, register_action

    previous = get_authorization_port()

    class TestAuthorizationPort:
        def authorize(self, principal, action_key, **kwargs):  # type: ignore[no-untyped-def]
            return CoreActionLevel(authorize(principal, action_key, **kwargs).value)

        def register_action(self, key, level, description, **kwargs):  # type: ignore[no-untyped-def]
            return register_action(key, SecurityActionLevel(level.value), description, **kwargs)

    set_authorization_port(TestAuthorizationPort())
    from drillai.ai.tools import install_default_tools

    install_default_tools()
    try:
        yield
    finally:
        set_authorization_port(previous)
