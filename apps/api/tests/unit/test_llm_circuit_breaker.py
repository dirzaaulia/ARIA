"""Unit tests for ProviderCircuitBreaker & ZeroCostLLMRouter failover."""

import httpx
import pytest

from aria.domain.entities import AgentRole
from aria.infrastructure.config.settings import Settings
from aria.infrastructure.llm.circuit_breaker import CircuitState, ProviderCircuitBreaker
from aria.infrastructure.llm.zero_cost_router import ZeroCostLLMRouter


def test_circuit_breaker_opens_and_recovers() -> None:
    cb = ProviderCircuitBreaker(failure_threshold=2, cooldown_s=0.0)
    assert cb.allow_request("gemini-free") is True
    cb.record_failure("gemini-free", "429")
    assert cb.snapshot("gemini-free")["state"] == CircuitState.CLOSED.value
    cb.record_failure("gemini-free", "429")
    assert cb.allow_request("gemini-free") is True  # cooldown=0 -> HALF_OPEN
    cb.record_success("gemini-free")
    assert cb.snapshot("gemini-free")["state"] == CircuitState.CLOSED.value
    assert cb.snapshot("gemini-free")["failures"] == 0


@pytest.mark.asyncio
async def test_router_failover_and_circuit_skip(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = Settings(gemini_api_key="g-key", groq_api_key="q-key", openrouter_api_key="")
    cb = ProviderCircuitBreaker(failure_threshold=1, cooldown_s=60.0)
    router = ZeroCostLLMRouter(cfg, breaker=cb)

    async def fail_gemini(system: str, prompt: str, model: str = "") -> dict[str, object]:
        req = httpx.Request("POST", "https://example.com")
        resp = httpx.Response(500, request=req)
        raise httpx.HTTPStatusError("boom", request=req, response=resp)

    async def ok_groq(
        url: str, key: str, model: str, system: str, prompt: str, provider_id: str
    ) -> dict[str, object]:
        return {
            "provider": provider_id,
            "model": model,
            "content": "ok-from-groq",
            "tokens_in": 1,
            "tokens_out": 1,
        }

    monkeypatch.setattr(router, "_call_gemini", fail_gemini)
    monkeypatch.setattr(router, "_call_openai_compat", ok_groq)

    res = await router.complete("sys", "hi", AgentRole.IMPLEMENTER)
    assert res["provider"] == "groq-free"
    assert res["content"] == "ok-from-groq"
    assert router.provider_status()[0]["circuit_state"] == CircuitState.OPEN.value


@pytest.mark.asyncio
async def test_multi_model_fallback_within_gemini(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = Settings(
        gemini_api_key="g-key",
        gemini_models="gemini-3.8-flash,gemini-4-hydrogen",
        groq_api_key="",
        openrouter_api_key="",
    )
    router = ZeroCostLLMRouter(cfg)
    seen: list[str] = []

    async def mock_gemini(system: str, prompt: str, model: str = "") -> dict[str, object]:
        seen.append(model)
        if model == "gemini-3.8-flash":
            req = httpx.Request("POST", "https://example.com")
            raise httpx.HTTPStatusError("503", request=req, response=httpx.Response(503, request=req))
        return {"provider": "gemini-free", "model": model, "content": "ok", "tokens_in": 1, "tokens_out": 1}

    monkeypatch.setattr(router, "_call_gemini", mock_gemini)
    res = await router.complete("sys", "hi", AgentRole.IMPLEMENTER)
    assert seen == ["gemini-3.8-flash", "gemini-3.8-flash", "gemini-4-hydrogen"]
    assert res["model"] == "gemini-4-hydrogen"
