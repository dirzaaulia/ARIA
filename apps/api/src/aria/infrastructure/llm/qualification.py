"""Graded capability & tool-calling qualification for $0 & stealth LLM models."""

import asyncio
from typing import Any

import httpx

from aria.domain.model_registry import ModelLifecycle, ModelTrustTier, RegisteredModel
from aria.domain.ports import ModelRegistryPort
from aria.domain.work_privacy import is_gateway_allowed
from aria.infrastructure.config.settings import Settings
from aria.infrastructure.llm.benchmark_suite import (
    CODING_PROMPT,
    JSON_PROMPT,
    REASONING_PROMPT,
    TOOL_MESSAGES,
    TOOL_SPEC,
    apply_latency_factor,
    score_coding,
    score_json,
    score_reasoning,
    score_tool_call,
)
from aria.infrastructure.llm.failure_policy import classify_failure
from aria.infrastructure.llm.http_caller import (
    call_gemini_rest,
    call_gemini_tools,
    call_openai_compat_rest,
    call_openai_compat_tools,
)
from aria.infrastructure.llm.provider_catalog import (
    GATEWAY_BY_ID,
    resolve_gateway_key,
    resolve_gateway_url,
)


def _is_busy_error(exc: Exception) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in {429, 503}
    return isinstance(exc, httpx.TimeoutException)


class ModelQualificationService:
    """Runs graded coding, JSON, reasoning & tool-calling probes for $0 models."""

    def __init__(self, settings: Settings, registry: ModelRegistryPort) -> None:
        self._settings = settings
        self._registry = registry

    def _endpoint(self, model: RegisteredModel) -> tuple[str, str, str]:
        spec = GATEWAY_BY_ID.get(model.gateway)
        if spec is None:
            raise ValueError(f"Unknown gateway: {model.gateway}")
        privacy = self._settings.build_work_privacy_config()
        is_stealth = model.trust_tier == ModelTrustTier.UNTRUSTED_STEALTH
        if not is_gateway_allowed(privacy, model.gateway, model.model_id, is_stealth=is_stealth):
            raise PermissionError(f"Gateway '{model.gateway}' is blocked by Work Privacy Mode")
        key = resolve_gateway_key(spec, self._settings)
        base_url = resolve_gateway_url(spec, self._settings)
        if not base_url or (not key and not spec.allows_anonymous_chat):
            raise PermissionError(f"Missing API credentials for gateway '{model.gateway}'")
        return spec.id, base_url, key

    async def _probe_text(self, model: RegisteredModel, prompt: str) -> tuple[str, float]:
        gw_id, base_url, key = self._endpoint(model)
        for attempt in range(2):
            try:
                if gw_id == "gemini":
                    res = await call_gemini_rest(key, model.model_id, "", prompt, timeout_s=30.0)
                else:
                    chat_url = f"{base_url.rstrip('/')}/chat/completions"
                    res = await call_openai_compat_rest(
                        chat_url, key, model.model_id, "", prompt, gw_id, timeout_s=30.0
                    )
                return str(res.get("content", "")), float(res.get("latency_ms", 0.0))
            except Exception as exc:
                if attempt == 0 and _is_busy_error(exc):
                    await asyncio.sleep(1.5)
                    continue
                raise
        return "", 0.0

    async def _probe_tool_call(self, model: RegisteredModel) -> tuple[float, float]:
        gw_id, base_url, key = self._endpoint(model)
        try:
            if gw_id == "gemini":
                res = await call_gemini_tools(
                    key, model.model_id, TOOL_MESSAGES, [TOOL_SPEC], timeout_s=30.0
                )
            else:
                chat_url = f"{base_url.rstrip('/')}/chat/completions"
                res = await call_openai_compat_tools(
                    chat_url, key, model.model_id, TOOL_MESSAGES, [TOOL_SPEC], gw_id, timeout_s=30.0
                )
            return score_tool_call(res), float(res.latency_ms)
        except Exception:
            return 0.0, 0.0

    async def qualify_model(self, registry_id: str) -> dict[str, Any]:
        model = await self._registry.get_model(registry_id)
        if model is None:
            raise KeyError(f"Model '{registry_id}' not found in registry")

        latencies: list[float] = []
        scores: dict[str, float] = {}
        last_exc: Exception | None = None
        probes = (
            ("coding", CODING_PROMPT, score_coding),
            ("classification", JSON_PROMPT, score_json),
            ("reasoning", REASONING_PROMPT, score_reasoning),
        )
        for cat, prompt, scorer in probes:
            try:
                out, ms = await self._probe_text(model, prompt)
                latencies.append(ms)
                scores[cat] = scorer(out)
            except Exception as exc:
                last_exc = exc
                break

        if not scores and last_exc is not None:
            action = classify_failure(last_exc)
            next_st = action.next_status or ModelLifecycle.DEGRADED
            preserve = next_st != ModelLifecycle.DISABLED
            await self._registry.update_qualification(
                registry_id,
                status=next_st,
                benchmark_score=model.benchmark_score if preserve else 0.0,
                category_scores=model.category_scores if preserve else {},
                avg_latency_ms=model.avg_latency_ms if preserve else 0.0,
                preserve_benchmark=preserve,
            )
            return {
                "id": registry_id,
                "status": next_st.value,
                "benchmark_score": model.benchmark_score if (preserve and model.last_verified) else None,
                "error": str(last_exc)[:200],
            }

        tool_score, ms_tool = await self._probe_tool_call(model)
        if ms_tool > 0:
            latencies.append(ms_tool)
        scores["tool_calling"] = tool_score
        avg_ms = round(sum(latencies) / (len(latencies) or 1), 1)
        text_vals = [
            scores.get("coding", 0.0),
            scores.get("classification", 0.0),
            scores.get("reasoning", 0.0),
        ]
        text_avg = round(sum(text_vals) / 3.0, 1)
        raw_overall = (sum(text_vals) + tool_score) / 4.0
        overall = apply_latency_factor(raw_overall, avg_ms)
        scores["fallback"] = text_avg
        is_partial = last_exc is not None
        status = ModelLifecycle.ACTIVE if (not is_partial and text_avg >= 50.0) else ModelLifecycle.DEGRADED
        health = 65.0 if is_partial else 100.0
        await self._registry.update_qualification(
            registry_id,
            status=status,
            benchmark_score=overall,
            category_scores=scores,
            avg_latency_ms=avg_ms,
            health_score=health,
        )
        return {
            "id": registry_id,
            "status": status.value,
            "benchmark_score": overall,
            "category_scores": scores,
            "avg_latency_ms": avg_ms,
        }
