"""Security headers & $0 sliding-window in-memory rate limiter for heavy endpoints."""

import time
from collections import defaultdict, deque
from typing import Any

from fastapi import Request, Response
from fastapi.responses import JSONResponse

_RATE_LIMITED_SUFFIXES = ("/turns", "/voice/synthesize", "/workspaces/clone")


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


def apply_security_headers(response: Response) -> Response:
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


async def security_and_rate_limit_middleware(
    request: Request, call_next: Any, limiter: SlidingWindowRateLimiter
) -> Response:
    if is_heavy_endpoint(request.url.path):
        client_ip = request.client.host if request.client else "unknown"
        if not limiter.allow(client_ip):
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded for heavy endpoint"},
            )
    resp: Response = await call_next(request)
    return apply_security_headers(resp)
