"""In-memory HttpOnly session cookie & one-time magic-link store ($0 local-first)."""

import ipaddress
import secrets
import time

_TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")
_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}


class SessionAuthStore:
    """Manages short-lived one-time magic codes and 7-day HttpOnly session IDs."""

    def __init__(self, session_ttl_s: float = 604800.0, magic_ttl_s: float = 300.0) -> None:
        self._session_ttl = session_ttl_s
        self._magic_ttl = magic_ttl_s
        self._sessions: dict[str, float] = {}
        self._magic_codes: dict[str, float] = {}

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
