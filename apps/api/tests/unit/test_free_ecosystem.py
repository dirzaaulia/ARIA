"""Unit tests for $0 Free LLM Ecosystem: trust isolation, failure policy, discovery, qualification."""

from typing import Any

import httpx
import pytest

from aria.domain.agent_tools import LLMMessage, LLMToolResponse, ToolCall, ToolSpec
from aria.domain.entities import AgentRole
from aria.domain.model_registry import (
    ModelLifecycle,
    ModelTrustTier,
    RegisteredModel,
    TrustIsolationPolicy,
)
from aria.infrastructure.config.settings import Settings
from aria.infrastructure.llm import qualification as qual_mod
from aria.infrastructure.llm.discovery_engine import ModelDiscoveryEngine
from aria.infrastructure.llm.failure_policy import classify_failure
from aria.infrastructure.llm.qualification import ModelQualificationService
from aria.infrastructure.llm.zero_cost_router import ZeroCostLLMRouter


class FakeRegistryRepo:
    def __init__(self, initial: list[RegisteredModel] | None = None) -> None:
        self.items: dict[str, RegisteredModel] = {m.id: m for m in (initial or [])}

    async def upsert_many(self, models: list[RegisteredModel]) -> int:
        for m in models:
            if m.id not in self.items:
                self.items[m.id] = m
        return len(models)

    async def list_models(
        self, status: ModelLifecycle | None = None, gateway: str | None = None
    ) -> list[RegisteredModel]:
        return [
            m
            for m in self.items.values()
            if (status is None or m.status == status) and (gateway is None or m.gateway == gateway)
        ]

    async def get_model(self, registry_id: str) -> RegisteredModel | None:
        return self.items.get(registry_id)

    async def update_health(
        self,
        registry_id: str,
        *,
        success: bool,
        latency_ms: float,
        status: ModelLifecycle | None = None,
        cooldown_seconds: float = 0.0,
    ) -> None:
        if m := self.items.get(registry_id):
            if status is not None:
                m.status = status
            m.health_score = 100.0 if success else 50.0

    async def update_qualification(
        self,
        registry_id: str,
        *,
        status: ModelLifecycle,
        benchmark_score: float,
        category_scores: dict[str, float],
        avg_latency_ms: float,
        preserve_benchmark: bool = False,
        health_score: float | None = None,
    ) -> None:
        if m := self.items.get(registry_id):
            m.status = status
            m.health_score = (
                health_score
                if health_score is not None
                else (max(10.0, m.health_score - 25.0) if preserve_benchmark else 100.0)
            )
            if not (preserve_benchmark and m.last_verified is not None) and not preserve_benchmark:
                m.benchmark_score = benchmark_score
                m.category_scores = category_scores
                m.avg_latency_ms = avg_latency_ms


def test_trust_isolation_policy_blocks_stealth_on_private_context() -> None:
    stealth = RegisteredModel(
        id="kilo:stealth/glyph-cluster",
        provider="Kilo",
        gateway="kilo",
        model_id="stealth/glyph-cluster",
        display_name="Glyph Cluster",
        trust_tier=ModelTrustTier.UNTRUSTED_STEALTH,
    )
    trusted = RegisteredModel(
        id="groq:gpt-oss-120b",
        provider="Groq",
        gateway="groq",
        model_id="openai/gpt-oss-120b",
        display_name="GPT OSS 120B",
        trust_tier=ModelTrustTier.TRUSTED,
    )
    has_priv = TrustIsolationPolicy.contains_private_context(
        "You are ARIA.", "Objective: edit repo\nContext: read AGENTS.md"
    )
    assert has_priv is True
    assert TrustIsolationPolicy.is_allowed(stealth, has_priv) is False
    assert TrustIsolationPolicy.is_allowed(stealth, False) is True
    assert TrustIsolationPolicy.is_allowed(trusted, has_priv) is True


def test_classify_failure_policies() -> None:
    req = httpx.Request("POST", "https://example.com")
    err_429 = httpx.HTTPStatusError("429", request=req, response=httpx.Response(429))
    err_503 = httpx.HTTPStatusError("503", request=req, response=httpx.Response(503))
    err_401 = httpx.HTTPStatusError("401", request=req, response=httpx.Response(401))
    assert classify_failure(err_429).category == "rate_limit"
    assert classify_failure(err_503).cooldown_seconds == 30.0
    assert classify_failure(err_401).next_status == ModelLifecycle.DISABLED
    assert classify_failure(None, empty_response=True).category == "empty_response"
    assert classify_failure(httpx.TimeoutException("timeout")).retry_once is True


@pytest.mark.asyncio
async def test_discovery_engine_kilo_and_opencode_stealth(monkeypatch: pytest.MonkeyPatch) -> None:
    repo = FakeRegistryRepo()
    cfg = Settings(
        gemini_api_key="", groq_api_key="", openrouter_api_key="", allow_untrusted_stealth_models=True
    )
    engine = ModelDiscoveryEngine(cfg, registry=repo)

    async def fake_get(self: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
        req = httpx.Request("GET", url)
        if "kilo.ai" in url:
            data = [
                {
                    "id": "stealth/glyph-cluster",
                    "name": "Glyph Cluster",
                    "pricing": {"prompt": "0", "completion": "0"},
                }
            ]
            return httpx.Response(200, request=req, json={"data": data})
        if "opencode.ai" in url:
            return httpx.Response(200, request=req, json={"data": [{"id": "big-pickle"}]})
        return httpx.Response(200, request=req, json={"data": []})

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    summary = await engine.discover_all()
    assert summary["by_gateway"]["kilo"] == 1
    assert summary["by_gateway"]["opencode"] == 1
    kilo_model = await repo.get_model("kilo:stealth/glyph-cluster")
    assert kilo_model is not None
    assert kilo_model.trust_tier == ModelTrustTier.UNTRUSTED_STEALTH
    assert kilo_model.status == ModelLifecycle.DISCOVERED


@pytest.mark.asyncio
async def test_qualification_promotes_model_and_updates_latency(monkeypatch: pytest.MonkeyPatch) -> None:
    model = RegisteredModel(
        id="opencode:big-pickle",
        provider="OpenCode Zen",
        gateway="opencode",
        model_id="big-pickle",
        display_name="Big Pickle",
        trust_tier=ModelTrustTier.UNTRUSTED_STEALTH,
        status=ModelLifecycle.DISCOVERED,
    )
    repo = FakeRegistryRepo([model])
    svc = ModelQualificationService(
        Settings(opencode_api_key="zen-test", allow_untrusted_stealth_models=True), repo
    )

    async def fake_compat(
        url: str, key: str, model_id: str, system: str, prompt: str, pid: str, timeout_s: float = 30.0
    ) -> dict[str, Any]:
        if "merge_intervals" in prompt:
            code = (
                "def merge_intervals(intervals: list[list[int]]) -> list[list[int]]:\n"
                "    if not intervals:\n        return []\n"
                "    intervals.sort()\n    res = [intervals[0]]\n"
                "    for s, e in intervals[1:]:\n"
                "        if s <= res[-1][1]:\n            res[-1][1] = max(res[-1][1], e)\n"
                "        else:\n            res.append([s, e])\n"
                "    return res"
            )
            return {"content": code, "latency_ms": 120.0}
        if "Compute (17 * 6)" in prompt:
            return {"content": "ANSWER: 83\nPARITY: odd", "latency_ms": 120.0}
        return {"content": '{"intent": "bugfix", "priority": 4, "files": ["auth.py"]}', "latency_ms": 120.0}

    async def fake_tools(
        url: str,
        key: str,
        model_id: str,
        messages: list[LLMMessage],
        tools: list[ToolSpec],
        pid: str,
        timeout_s: float = 30.0,
    ) -> LLMToolResponse:
        return LLMToolResponse(
            provider=pid,
            model=model_id,
            content="",
            tool_calls=(ToolCall(id="tc-1", name="read_file", arguments={"path": "README.md"}),),
            latency_ms=90.0,
        )

    monkeypatch.setattr(qual_mod, "call_openai_compat_rest", fake_compat)
    monkeypatch.setattr(qual_mod, "call_openai_compat_tools", fake_tools)
    res = await svc.qualify_model("opencode:big-pickle")
    assert res["status"] == "active"
    assert res["benchmark_score"] == 100.0
    assert res["category_scores"]["tool_calling"] == 100.0
    updated = await repo.get_model("opencode:big-pickle")
    assert updated is not None and updated.status == ModelLifecycle.ACTIVE


@pytest.mark.asyncio
async def test_router_isolates_untrusted_stealth_when_private_context_present(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stealth = RegisteredModel(
        id="llm7:default",
        provider="LLM7.io",
        gateway="llm7",
        model_id="default",
        display_name="LLM7 Default",
        trust_tier=ModelTrustTier.UNTRUSTED_STEALTH,
        status=ModelLifecycle.ACTIVE,
        benchmark_score=100.0,
    )
    trusted = RegisteredModel(
        id="groq:openai/gpt-oss-120b",
        provider="Groq",
        gateway="groq",
        model_id="openai/gpt-oss-120b",
        display_name="GPT OSS 120B",
        trust_tier=ModelTrustTier.TRUSTED,
        status=ModelLifecycle.ACTIVE,
        benchmark_score=80.0,
    )
    repo = FakeRegistryRepo([stealth, trusted])
    router = ZeroCostLLMRouter(
        Settings(
            gemini_api_key="",
            groq_api_key="gsk-ok",
            openrouter_api_key="",
            allow_untrusted_stealth_models=True,
        ),
        registry=repo,
    )
    seen_providers: list[str] = []

    async def fake_compat(
        url: str, key: str, model: str, system: str, prompt: str, pid: str
    ) -> dict[str, Any]:
        seen_providers.append(pid)
        return {"provider": pid, "model": model, "content": "ok", "tokens_in": 1, "tokens_out": 1}

    monkeypatch.setattr(router, "_call_openai_compat", fake_compat)
    res_priv = await router.complete(
        "Objective: fix auth\nContext: .env tokens", "Help", AgentRole.IMPLEMENTER
    )
    assert res_priv["provider"] == "groq"

    res_pub = await router.complete("Synthetic test", "Write is_even", AgentRole.IMPLEMENTER)
    assert res_pub["provider"] == "llm7"
    assert seen_providers == ["groq", "llm7"]


@pytest.mark.asyncio
async def test_router_round_robin_and_lowest_latency_policies(monkeypatch: pytest.MonkeyPatch) -> None:
    from aria.domain.model_registry import RoutingPolicy

    m_fast = RegisteredModel(
        id="groq:qwen/qwen3.8-27b",
        provider="Groq",
        gateway="groq",
        model_id="qwen/qwen3.8-27b",
        display_name="Qwen 3.8",
        trust_tier=ModelTrustTier.TRUSTED,
        status=ModelLifecycle.ACTIVE,
        benchmark_score=85.0,
        avg_latency_ms=250.0,
    )
    m_smart = RegisteredModel(
        id="openrouter:nvidia/nemotron-3-ultra-550b-a55b:free",
        provider="OpenRouter",
        gateway="openrouter",
        model_id="nvidia/nemotron-3-ultra-550b-a55b:free",
        display_name="Nemotron 3 Ultra",
        trust_tier=ModelTrustTier.TRUSTED,
        status=ModelLifecycle.ACTIVE,
        benchmark_score=96.0,
        avg_latency_ms=2800.0,
    )
    repo = FakeRegistryRepo([m_fast, m_smart])
    router = ZeroCostLLMRouter(
        Settings(gemini_api_key="", groq_api_key="gsk-ok", openrouter_api_key="or-ok"),
        registry=repo,
    )
    seen: list[str] = []

    async def fake_compat(
        url: str, key: str, model: str, system: str, prompt: str, pid: str
    ) -> dict[str, Any]:
        seen.append(pid)
        return {"provider": pid, "model": model, "content": "ok", "tokens_in": 1, "tokens_out": 1}

    monkeypatch.setattr(router, "_call_openai_compat", fake_compat)
    router.set_routing_policy(RoutingPolicy.ROUND_ROBIN)
    await router.complete("Public", "Ping 1", AgentRole.IMPLEMENTER)
    await router.complete("Public", "Ping 2", AgentRole.IMPLEMENTER)
    assert len(set(seen)) == 2

    seen.clear()
    router.set_routing_policy(RoutingPolicy.LOWEST_LATENCY)
    await router.complete("Public", "Ping 3", AgentRole.IMPLEMENTER)
    assert seen == ["groq"]
