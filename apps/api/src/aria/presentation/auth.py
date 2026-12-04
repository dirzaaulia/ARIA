"""Local-first API & WebSocket auth: HttpOnly session cookie, Trusted Proxy, Bearer & WS ticket."""

import hmac
import secrets
import time

from fastapi import HTTPException, WebSocket, status
from fastapi.requests import HTTPConnection

from aria.infrastructure.config.settings import Settings
from aria.presentation.auth_sessions import SessionAuthStore, is_trusted_proxy_ip
from aria.presentation.cf_access import verify_cf_access_jwt

_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}
SESSION_COOKIE_NAME = "aria_session"


class WsTicketStore:
    """In-memory single-use, short-lived WebSocket ticket store (TTL=30s)."""

    def __init__(self, ttl_seconds: float = 30.0) -> None:
        self._ttl = ttl_seconds
        self._tickets: dict[str, float] = {}

    def issue(self) -> str:
        now = time.monotonic()
        self._tickets = {k: exp for k, exp in self._tickets.items() if exp > now}
        ticket = f"wst-{secrets.token_urlsafe(24)}"
        self._tickets[ticket] = now + self._ttl
        return ticket

    def consume(self, ticket: str) -> bool:
        if not ticket:
            return False
        exp = self._tickets.pop(ticket, 0.0)
        return exp > time.monotonic()


ws_ticket_store = WsTicketStore(ttl_seconds=30.0)
session_auth_store = SessionAuthStore()


def _is_local_request(client_host: str | None, headers: dict[str, str]) -> bool:
    if any(k.lower() in {"x-forwarded-for", "x-forwarded-host"} for k in headers):
        return False
    return (client_host or "") in _LOOPBACK_HOSTS


def _check_token(expected: str, provided: str) -> bool:
    return bool(expected) and hmac.compare_digest(provided.encode(), expected.encode())


def _extract_bearer(auth_header: str) -> str:
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return ""


def _resolve_settings(request_or_ws: HTTPConnection) -> Settings:
    container = getattr(request_or_ws.app.state, "container", None)
    if container is not None:
        return container.settings
    from aria.infrastructure.config.settings import get_settings

    return get_settings()


def _matches_trusted_identity(settings: Settings, client_host: str | None, headers: dict[str, str]) -> bool:
    allowed = {e.strip().lower() for e in settings.trusted_proxy_emails.split(",") if e.strip()}
    if not allowed:
        return False
    lower_hdrs = {k.lower(): v.strip() for k, v in headers.items()}
    if (
        settings.cf_access_team_domain
        and settings.cf_access_aud
        and (jwt_tok := lower_hdrs.get("cf-access-jwt-assertion", ""))
        and verify_cf_access_jwt(jwt_tok, settings.cf_access_team_domain, settings.cf_access_aud, allowed)
    ):
        return True
    if not is_trusted_proxy_ip(client_host):
        return False
    ts_user = lower_hdrs.get("tailscale-user-login", "").lower()
    return bool(ts_user) and ts_user in allowed


async def verify_api_token(request: HTTPConnection) -> None:
    """Enforce session cookie, trusted proxy identity, or Bearer token when remote/configured."""
    settings = _resolve_settings(request)
    headers = dict(request.headers)
    client_host = request.client.host if request.client else None

    if await session_auth_store.validate_session_async(request.cookies.get(SESSION_COOKIE_NAME, "")):
        return
    if _matches_trusted_identity(settings, client_host, headers):
        return

    if not settings.api_token:
        if settings.require_auth_on_remote and (
            settings.is_remote_bind() or not _is_local_request(client_host, headers)
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="ARIA_API_TOKEN must be configured for remote access",
            )
        return

    token = _extract_bearer(headers.get("authorization", ""))
    if not token and request.scope.get("method") == "GET" and "/artifacts/" in request.url.path:
        token = request.query_params.get("token", "")
    if not _check_token(settings.api_token, token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing authentication",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def verify_ws_token(websocket: WebSocket) -> bool:
    """Validate WebSocket via HttpOnly session cookie, trusted proxy, ?ticket=, or Bearer."""
    settings = _resolve_settings(websocket)
    headers = dict(websocket.headers)
    client_host = websocket.client.host if websocket.client else None

    if await session_auth_store.validate_session_async(websocket.cookies.get(SESSION_COOKIE_NAME, "")):
        return True
    if _matches_trusted_identity(settings, client_host, headers):
        return True

    if not settings.api_token:
        return not (
            settings.require_auth_on_remote
            and (settings.is_remote_bind() or not _is_local_request(client_host, headers))
        )

    if ticket := websocket.query_params.get("ticket", ""):
        return ws_ticket_store.consume(ticket)
    return _check_token(settings.api_token, _extract_bearer(headers.get("authorization", "")))
