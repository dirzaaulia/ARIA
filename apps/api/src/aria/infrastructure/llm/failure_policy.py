"""Differentiated failure classification & cooldown policy for $0 LLM providers."""

from dataclasses import dataclass

import httpx

from aria.domain.model_registry import ModelLifecycle


@dataclass(frozen=True)
class FailureAction:
    category: str
    cooldown_seconds: float
    retry_once: bool
    next_status: ModelLifecycle | None


def classify_failure(exc: Exception | None, *, empty_response: bool = False) -> FailureAction:
    """Maps HTTP / network / anomaly failures to health cooldown and lifecycle transitions."""
    if empty_response:
        return FailureAction("empty_response", 45.0, False, ModelLifecycle.DEGRADED)

    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code == 429:
            return FailureAction("rate_limit", 120.0, False, ModelLifecycle.DEGRADED)
        if code == 503:
            return FailureAction("unavailable", 30.0, False, ModelLifecycle.DEGRADED)
        if code in {500, 502, 504}:
            return FailureAction("server_error", 60.0, True, ModelLifecycle.DEGRADED)
        if code in {401, 403}:
            return FailureAction("auth_error", 3600.0, False, ModelLifecycle.DISABLED)
        if code == 404:
            return FailureAction("not_found", 3600.0, False, ModelLifecycle.DISABLED)
        if code == 400:
            try:
                body = exc.response.text.lower()
            except httpx.ResponseNotRead:
                body = ""
            if any(k in body for k in ("context", "length", "token")):
                return FailureAction("context_overflow", 0.0, False, None)

    if isinstance(exc, httpx.TimeoutException):
        return FailureAction("timeout", 45.0, True, ModelLifecycle.DEGRADED)

    return FailureAction("unknown", 60.0, False, ModelLifecycle.DEGRADED)
