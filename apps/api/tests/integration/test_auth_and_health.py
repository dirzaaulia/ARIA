"""Integration tests for Bearer token auth guard & /health/ready probe."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from aria.domain.entities import AgentCapabilities
from aria.infrastructure.config.settings import Settings
from aria.presentation.main import create_app


def _empty_providers() -> list[dict[str, object]]:
    return []


def _make_test_app(settings: Settings) -> FastAPI:
    app = create_app(settings)
    fake_session = AsyncMock()
    fake_session.__aenter__ = AsyncMock(return_value=fake_session)
    fake_session.__aexit__ = AsyncMock(return_value=False)
    fake_session.execute = AsyncMock(return_value=None)
    fake_session.scalar = AsyncMock(return_value="vector")

    acp_caps = AgentCapabilities("agy", "Antigravity", "acp", (), available=False)
    app.state.container = SimpleNamespace(
        settings=settings,
        db=SimpleNamespace(session_factory=lambda: fake_session, checkpointer=object()),
        acp_gateway=SimpleNamespace(discover=AsyncMock(return_value=acp_caps)),
        llm_router=SimpleNamespace(provider_status=_empty_providers),
        mcp_registry=SimpleNamespace(list_servers=AsyncMock(return_value=[])),
        verifier=SimpleNamespace(android_status=AsyncMock(return_value={"available": False})),
    )
    return app


def test_bearer_token_required_when_configured() -> None:
    app = _make_test_app(Settings(api_token="secret-123"))
    client = TestClient(app, raise_server_exceptions=False)

    assert client.get("/health").status_code == 200
    assert client.get("/api/agents/fleet").status_code == 401
    assert client.get("/api/agents/fleet", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert (
        client.get("/api/agents/fleet", headers={"Authorization": "Bearer secret-123"}).status_code
        == 200
    )


def test_remote_forwarded_request_rejected_without_token() -> None:
    app = _make_test_app(Settings(api_token="", require_auth_on_remote=True))
    client = TestClient(app, raise_server_exceptions=False)

    assert client.get("/api/agents/fleet").status_code == 200
    res = client.get("/api/agents/fleet", headers={"X-Forwarded-Host": "aria.tailnet.ts.net"})
    assert res.status_code == 401


def test_health_ready_returns_ready() -> None:
    app = _make_test_app(Settings(api_token=""))
    client = TestClient(app)
    res = client.get("/health/ready")
    assert res.status_code == 200
    assert res.json() == {"status": "ready", "database": True, "pgvector": True, "checkpointer": True}


def test_ws_ticket_single_use_and_auth() -> None:
    app = _make_test_app(Settings(api_token="secret-123"))
    client = TestClient(app, raise_server_exceptions=False)

    assert client.post("/api/auth/ws-ticket").status_code == 401
    res = client.post("/api/auth/ws-ticket", headers={"Authorization": "Bearer secret-123"})
    assert res.status_code == 200
    ticket = res.json()["ticket"]
    assert ticket.startswith("wst-")

    from aria.presentation.auth import ws_ticket_store

    assert ws_ticket_store.consume(ticket) is True
    assert ws_ticket_store.consume(ticket) is False


def test_httponly_cookie_and_magic_code_session() -> None:
    app = _make_test_app(Settings(api_token="secret-123"))
    client = TestClient(app, raise_server_exceptions=False)

    from aria.presentation.auth import session_auth_store

    code = session_auth_store.issue_magic_code()
    res = client.post("/api/auth/session", json={"magic_code": code})
    assert res.status_code == 200
    assert "aria_session" in res.cookies
    assert client.get("/api/agents/fleet").status_code == 200

    # Magic code is single-use
    assert client.post("/api/auth/session", json={"magic_code": code}).status_code == 401

    # Logout revokes session
    client.delete("/api/auth/session")
    assert client.get("/api/agents/fleet").status_code == 401


def test_trusted_proxy_identity_header() -> None:
    app = _make_test_app(Settings(api_token="secret-123", trusted_proxy_emails="dev@example.com"))
    client = TestClient(app, raise_server_exceptions=False)
    res = client.get("/api/agents/fleet", headers={"Tailscale-User-Login": "dev@example.com"})
    assert res.status_code == 200
