"""Unit tests for graded benchmark scoring & 429/503 benchmark preservation."""

from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from aria.domain.model_registry import ModelLifecycle, ModelTrustTier, RegisteredModel
from aria.infrastructure.config.settings import Settings
from aria.infrastructure.llm import qualification as qual_mod
from aria.infrastructure.llm.benchmark_suite import (
    apply_latency_factor,
    score_coding,
    score_json,
    score_reasoning,
)
from aria.infrastructure.llm.qualification import ModelQualificationService


class _LocalFakeRepo:
    def __init__(self, model: RegisteredModel) -> None:
        self.items = {model.id: model}

    async def upsert_many(self, models: list[RegisteredModel]) -> int:
        return len(models)

    async def list_models(
        self, status: ModelLifecycle | None = None, gateway: str | None = None
    ) -> list[RegisteredModel]:
        return list(self.items.values())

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
        return None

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
            m.health_score = health_score if health_score is not None else max(10.0, m.health_score - 25.0)
            if not preserve_benchmark:
                m.benchmark_score = benchmark_score
                m.category_scores = category_scores
                m.avg_latency_ms = avg_latency_ms


def test_graded_benchmark_differentiates_partial_and_latency() -> None:
    partial_code = "```python\ndef merge_intervals(intervals):\n    return intervals\n```"
    assert 0.0 < score_coding(partial_code) < 100.0
    fenced_json = '```json\n{"intent": "bugfix", "priority": 3, "files": ["auth.py"]}\n```'
    assert 60.0 <= score_json(fenced_json) < 100.0
    partial_reason = "ANSWER: 83\nPARITY: odd\n83 equals 102 - 19"
    assert 50.0 <= score_reasoning(partial_reason) < 100.0
    assert apply_latency_factor(100.0, 4600.0) < 100.0


@pytest.mark.asyncio
async def test_qualification_preserves_prior_benchmark_on_429(monkeypatch: pytest.MonkeyPatch) -> None:
    model = RegisteredModel(
        id="gemini:gemini-3-flash-preview",
        provider="Google AI Studio",
        gateway="gemini",
        model_id="gemini-3-flash-preview",
        display_name="Gemini 3 Flash",
        trust_tier=ModelTrustTier.TRUSTED,
        status=ModelLifecycle.ACTIVE,
        health_score=100.0,
        benchmark_score=88.5,
        category_scores={"coding": 90.0},
        avg_latency_ms=1100.0,
        last_verified=datetime.now(UTC),
    )
    repo = _LocalFakeRepo(model)
    svc = ModelQualificationService(Settings(gemini_api_key="test-key"), repo)

    async def fake_sleep(_s: float) -> None:
        return None

    async def always_429(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        req = httpx.Request("POST", "https://generativelanguage.googleapis.com")
        resp = httpx.Response(429, request=req)
        raise httpx.HTTPStatusError("429 Too Many Requests", request=req, response=resp)

    monkeypatch.setattr(qual_mod.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(qual_mod, "call_gemini_rest", always_429)

    res = await svc.qualify_model("gemini:gemini-3-flash-preview")
    assert res["status"] == "degraded"
    assert res["benchmark_score"] == 88.5
    updated = await repo.get_model("gemini:gemini-3-flash-preview")
    assert updated is not None
    assert updated.benchmark_score == 88.5
    assert updated.health_score == 75.0


def test_classify_failure_handles_unread_streaming_400() -> None:
    from aria.infrastructure.llm.failure_policy import classify_failure

    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    resp = httpx.Response(400, request=req, stream=httpx.ByteStream(b'{"error":"bad"}'))
    exc = httpx.HTTPStatusError("400", request=req, response=resp)
    action = classify_failure(exc)
    assert action.category == "unknown"
