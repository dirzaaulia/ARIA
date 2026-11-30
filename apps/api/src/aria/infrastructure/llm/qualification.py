"""Synthetic 3-probe capability & tool-calling qualification for $0 & stealth models."""

import json
import re
from typing import Any

from aria.domain.agent_tools import LLMMessage, ToolSpec
from aria.domain.model_registry import ModelLifecycle, ModelTrustTier, RegisteredModel
from aria.domain.ports import ModelRegistryPort
from aria.domain.work_privacy import is_gateway_allowed
from aria.infrastructure.config.settings import Settings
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

_CODING_PROBE = "Write a Python function def is_even(n: int) -> bool returning n % 2 == 0. Code only."
_JSON_PROBE = 'Return valid JSON only: {"ok": true, "score": 1}'
_TOOL_SPEC = ToolSpec(
    name="read_file",
    description="Read text content from a file path",
    parameters={"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
    read_only=True,
)
_TOOL_MESSAGES = [
    LLMMessage(role="system", content="You must use the read_file tool when asked to read a file."),
    LLMMessage(role="user", content="Read README.md using read_file now."),
]
_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


class ModelQualificationService:
    """Runs non-private coding, JSON & tool-calling probes and promotes models to ACTIVE."""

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
        if gw_id == "gemini":
            res = await call_gemini_rest(key, model.model_id, "", prompt, timeout_s=30.0)
        else:
            chat_url = f"{base_url.rstrip('/')}/chat/completions"
            res = await call_openai_compat_rest(
                chat_url, key, model.model_id, "", prompt, gw_id, timeout_s=30.0
            )
        return str(res.get("content", "")), float(res.get("latency_ms", 0.0))

    async def _probe_tool_call(self, model: RegisteredModel) -> tuple[float, float]:
        gw_id, base_url, key = self._endpoint(model)
        try:
            if gw_id == "gemini":
                res = await call_gemini_tools(
                    key, model.model_id, _TOOL_MESSAGES, [_TOOL_SPEC], timeout_s=30.0
                )
            else:
                chat_url = f"{base_url.rstrip('/')}/chat/completions"
                res = await call_openai_compat_tools(
                    chat_url, key, model.model_id, _TOOL_MESSAGES, [_TOOL_SPEC], gw_id, timeout_s=30.0
                )
            ok = any(
                tc.name == "read_file" and "readme" in str(tc.arguments.get("path", "")).lower()
                for tc in res.tool_calls
            )
            return (100.0 if ok else 0.0), float(res.latency_ms)
        except Exception:
            return 0.0, 0.0

    async def qualify_model(self, registry_id: str) -> dict[str, Any]:
        model = await self._registry.get_model(registry_id)
        if model is None:
            raise KeyError(f"Model '{registry_id}' not found in registry")

        latencies: list[float] = []
        coding_score = 0.0
        json_score = 0.0
        try:
            code_out, ms1 = await self._probe_text(model, _CODING_PROBE)
            latencies.append(ms1)
            if "def is_even" in code_out:
                coding_score = 100.0

            json_out, ms2 = await self._probe_text(model, _JSON_PROBE)
            latencies.append(ms2)
            cleaned = _FENCE_RE.sub("", json_out).strip()
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict) and parsed.get("ok") is True:
                json_score = 100.0
        except Exception as exc:
            action = classify_failure(exc)
            next_st = action.next_status or ModelLifecycle.DEGRADED
            await self._registry.update_qualification(
                registry_id, status=next_st, benchmark_score=0.0, category_scores={}, avg_latency_ms=0.0
            )
            return {
                "id": registry_id,
                "status": next_st.value,
                "benchmark_score": 0.0,
                "error": str(exc)[:200],
            }

        tool_score, ms3 = await self._probe_tool_call(model)
        if ms3 > 0:
            latencies.append(ms3)
        text_avg = (coding_score + json_score) / 2.0
        overall = round((coding_score + json_score + tool_score) / 3.0, 1)
        avg_ms = round(sum(latencies) / (len(latencies) or 1), 1)
        status = ModelLifecycle.ACTIVE if text_avg >= 50.0 else ModelLifecycle.DEGRADED
        cats = {
            "coding": coding_score,
            "classification": json_score,
            "tool_calling": tool_score,
            "fallback": text_avg,
        }
        await self._registry.update_qualification(
            registry_id, status=status, benchmark_score=overall, category_scores=cats, avg_latency_ms=avg_ms
        )
        return {
            "id": registry_id,
            "status": status.value,
            "benchmark_score": overall,
            "category_scores": cats,
            "avg_latency_ms": avg_ms,
        }
