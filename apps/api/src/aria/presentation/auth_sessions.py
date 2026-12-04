"""DB-backed & in-memory HttpOnly session cookie + one-time magic-link store ($0)."""

import hashlib
import ipaddress
import secrets
import time
from datetime import UTC, datetime, timedelta
from typing import Any

_TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")
_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}


def hash_session_id(sid: str) -> str:
    return hashlib.sha256(sid.encode("utf-8")).hexdigest()


class SessionAuthStore:
    """Manages short-lived one-time magic codes and 30-day HttpOnly sessions."""

    def __init__(self, session_ttl_s: float = 2592000.0, magic_ttl_s: float = 300.0) -> None:
        self._session_ttl = session_ttl_s
        self._magic_ttl = magic_ttl_s
        self._sessions: dict[str, float] = {}
        self._magic_codes: dict[str, float] = {}
        self._repo: Any = None

    def attach_repo(self, repo: Any) -> None:
        self._repo = repo

    def detach_repo(self, repo: Any = None) -> None:
        if repo is None or self._repo is repo:
            self._repo = None

    def issue_magic_code(self) -> str:
        now = time.monotonic()
        self._magic_codes = {k: exp for k, exp in self._magic_codes.items() if exp > now}
        code = f"mlc-{secrets.token_urlsafe(24)}"
        self._magic_codes[code] = now + self._magic_ttl
        return code

    def consume_magic_code(self, code: str) -> bool:
        if not code:
            return False
        exp = self._magic_codes.pop(code, 0.0)
        return exp > time.monotonic()

    def create_session(self) -> str:
        now = time.monotonic()
        self._sessions = {k: exp for k, exp in self._sessions.items() if exp > now}
        sid = f"ars-{secrets.token_urlsafe(32)}"
        self._sessions[sid] = now + self._session_ttl
        return sid

    def validate_session(self, sid: str) -> bool:
        if not sid:
            return False
        exp = self._sessions.get(sid, 0.0)
        if exp <= time.monotonic():
            self._sessions.pop(sid, None)
            return False
        return True

    def revoke_session(self, sid: str) -> None:
        self._sessions.pop(sid, None)

    async def create_session_async(self) -> str:
        sid = self.create_session()
        if self._repo is not None:
            expires_at = datetime.now(UTC) + timedelta(seconds=self._session_ttl)
            await self._repo.save(hash_session_id(sid), expires_at)
        return sid

    async def validate_session_async(self, sid: str) -> bool:
        if not sid:
            return False
        if self.validate_session(sid):
            return True
        if self._repo is None:
            return False
        now_utc = datetime.now(UTC)
        exp_dt = await self._repo.exists_valid(hash_session_id(sid), now_utc)
        if exp_dt is None:
            return False
        rem = max(1.0, (exp_dt - now_utc).total_seconds())
        self._sessions[sid] = time.monotonic() + rem
        return True

    async def revoke_session_async(self, sid: str) -> None:
        self.revoke_session(sid)
        if sid and self._repo is not None:
            await self._repo.delete(hash_session_id(sid))


def is_trusted_proxy_ip(client_host: str | None) -> bool:
    """Allow trusted identity headers only from loopback or Tailscale CGNAT peers."""
    if not client_host:
        return False
    if client_host in _LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(client_host) in _TAILSCALE_NET
    except ValueError:
        return False
