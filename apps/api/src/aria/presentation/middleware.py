"""Security headers & proxy-aware sliding-window rate limiter ($0)."""

import ipaddress
import time
from collections import defaultdict, deque
from typing import Any

from fastapi import Request, Response
from fastapi.responses import JSONResponse

_RATE_LIMITED_SUFFIXES = ("/turns", "/voice/synthesize", "/workspaces/clone")
_LOOPBACK = {"127.0.0.1", "::1", "localhost", "testclient"}
_TRUSTED_PROXY_NETS = (
    ipaddress.ip_network("100.64.0.0/10"),  # Tailscale CGNAT
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),  # Docker bridges (Caddy)
    ipaddress.ip_network("192.168.0.0/16"),
)


def _is_trusted_forwarder(host: str | None) -> bool:
    if not host:
        return False
    if host in _LOOPBACK:
        return True
    try:
        ip = ipaddress.ip_address(host)
        return any(ip in net for net in _TRUSTED_PROXY_NETS)
    except ValueError:
        return False


def extract_client_ip(client_host: str | None, headers: Any) -> str:
    """Resolve real client IP from X-Forwarded-For only when behind a trusted proxy."""
    if _is_trusted_forwarder(client_host):
        xff = str(headers.get("x-forwarded-for", "") or "").strip()
        if xff:
            first = xff.split(",")[0].strip()
            if first:
                return first
    return client_host or "unknown"


class SlidingWindowRateLimiter:
    """Per-client-IP sliding window rate limiter with zero external dependencies."""

    def __init__(self, max_requests: int = 30, window_seconds: float = 60.0) -> None:
        self._max = max_requests
        self._window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, client_key: str) -> bool:
        now = time.monotonic()
        bucket = self._hits[client_key]
        cutoff = now - self._window
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self._max:
            return False
        bucket.append(now)
        return True


def is_heavy_endpoint(path: str) -> bool:
    return any(path.endswith(suffix) for suffix in _RATE_LIMITED_SUFFIXES)


def is_auth_login_endpoint(method: str, path: str) -> bool:
    return method.upper() == "POST" and path in {
        "/api/auth/session",
        "/api/auth/passkeys/login/options",
        "/api/auth/passkeys/login/verify",
    }


def apply_security_headers(response: Response) -> Response:
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


async def security_and_rate_limit_middleware(
    request: Request,
    call_next: Any,
    limiter: SlidingWindowRateLimiter,
    auth_limiter: SlidingWindowRateLimiter | None = None,
) -> Response:
    client_ip = extract_client_ip(request.client.host if request.client else None, request.headers)
    if (
        auth_limiter is not None
        and is_auth_login_endpoint(request.method, request.url.path)
        and not auth_limiter.allow(client_ip)
    ):
        return JSONResponse(
            status_code=429,
            content={"detail": "Too many authentication attempts; try again in 60s"},
        )
    if is_heavy_endpoint(request.url.path) and not limiter.allow(client_ip):
        return JSONResponse(
            status_code=429,
            content={"detail": "Rate limit exceeded for heavy endpoint"},
        )
    resp: Response = await call_next(request)
    return apply_security_headers(resp)
