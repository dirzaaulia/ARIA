"""Per-provider circuit breaker & exponential backoff for $0 REST LLM endpoints."""

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

import httpx


class CircuitState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass
class _ProviderHealth:
    failures: int = 0
    opened_at: float = 0.0
    state: CircuitState = CircuitState.CLOSED
    last_error: str | None = None


class ProviderCircuitBreaker:
    """Tracks per-provider failure streaks and opens the circuit for cooldown_s."""

    def __init__(self, failure_threshold: int = 3, cooldown_s: float = 60.0) -> None:
        self._threshold = failure_threshold
        self._cooldown_s = cooldown_s
        self._health: dict[str, _ProviderHealth] = {}

    def _entry(self, provider_id: str) -> _ProviderHealth:
        return self._health.setdefault(provider_id, _ProviderHealth())

    def allow_request(self, provider_id: str) -> bool:
        entry = self._entry(provider_id)
        if entry.state == CircuitState.CLOSED:
            return True
        if entry.state == CircuitState.OPEN and (time.monotonic() - entry.opened_at) >= self._cooldown_s:
            entry.state = CircuitState.HALF_OPEN
            return True
        return entry.state == CircuitState.HALF_OPEN

    def record_success(self, provider_id: str) -> None:
        entry = self._entry(provider_id)
        entry.failures = 0
        entry.state = CircuitState.CLOSED
        entry.last_error = None

    def record_failure(self, provider_id: str, error: str) -> None:
        entry = self._entry(provider_id)
        entry.failures += 1
        entry.last_error = error
        if entry.failures >= self._threshold or entry.state == CircuitState.HALF_OPEN:
            entry.state = CircuitState.OPEN
            entry.opened_at = time.monotonic()

    def snapshot(self, provider_id: str) -> dict[str, Any]:
        entry = self._entry(provider_id)
        if entry.state == CircuitState.OPEN and (time.monotonic() - entry.opened_at) >= self._cooldown_s:
            state = CircuitState.HALF_OPEN.value
        else:
            state = entry.state.value
        return {"state": state, "failures": entry.failures, "last_error": entry.last_error}


async def retry_transient[T](
    fn: Callable[[], Awaitable[T]],
    attempts: int = 2,
    base_delay: float = 0.4,
) -> T:
    """Retry transient HTTP 429/5xx or network timeouts with jittered backoff."""
    last_exc: Exception | None = None
    for idx in range(attempts):
        try:
            return await fn()
        except httpx.HTTPStatusError as exc:
            last_exc = exc
            if exc.response.status_code not in {429, 500, 502, 503, 504} or idx == attempts - 1:
                raise
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_exc = exc
            if idx == attempts - 1:
                raise
        await asyncio.sleep(base_delay * (2**idx) + random.uniform(0.0, 0.15))  # noqa: S311 - retry jitter, not security
    assert last_exc is not None
    raise last_exc
