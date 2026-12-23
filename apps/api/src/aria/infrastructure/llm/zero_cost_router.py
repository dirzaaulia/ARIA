"""Zero-cost REST LLM failover router with registry ranking, SSE streaming & trust isolation."""

import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from aria.domain.agent_tools import LLMMessage, LLMToolResponse, ToolSpec
from aria.domain.dlp import redact_secrets
from aria.domain.entities import AgentRole
from aria.domain.model_registry import RoutingPolicy, TrustIsolationPolicy
from aria.domain.ports import ModelRegistryPort
from aria.infrastructure.config.settings import Settings
from aria.infrastructure.llm.circuit_breaker import ProviderCircuitBreaker, retry_transient
from aria.infrastructure.llm.discovery_engine import ModelDiscoveryEngine
from aria.infrastructure.llm.failure_policy import classify_failure
from aria.infrastructure.llm.http_caller import (
    call_gemini_rest,
    call_gemini_tools,
    call_openai_compat_rest,
    call_openai_compat_tools,
)
from aria.infrastructure.llm.router_helpers import (
    build_text_candidates,
    build_tool_candidates,
    format_provider_status,
    rank_registry_models,
)
from aria.infrastructure.llm.sse_caller import (
    DeltaCallback,
    stream_gemini_tools,
    stream_openai_compat_tools,
)

logger = logging.getLogger("aria.llm_router")


class ZeroCostLLMRouter:
    """Implements LLMRouterPort & ToolLLMRouterPort across Tier A/B $0 gateways."""

    def __init__(
        self,
        settings: Settings,
        breaker: ProviderCircuitBreaker | None = None,
        registry: ModelRegistryPort | None = None,
    ) -> None:
        self._settings = settings
        self._breaker = breaker or ProviderCircuitBreaker(failure_threshold=3, cooldown_s=60.0)
        self._registry = registry
        try:
            self._policy = RoutingPolicy(settings.routing_policy)
        except ValueError:
            self._policy = RoutingPolicy.HYBRID_ADAPTIVE
        self._rr_cursor = 0
        self._sticky_models: dict[str, str] = {}

    def get_routing_policy(self) -> RoutingPolicy:
        return self._policy

    def set_routing_policy(self, policy: RoutingPolicy) -> RoutingPolicy:
        self._policy = policy
        return self._policy

    def provider_status(self) -> list[dict[str, Any]]:
        return format_provider_status(self._settings, self._breaker)

    async def _run_ranked(
        self,
        candidates: list[tuple[str, str | None, Callable[[], Awaitable[Any]]]],
        role: AgentRole,
        validator: Callable[[Any], bool],
    ) -> tuple[Any, float]:
        errors: list[str] = []
        t0 = time.perf_counter()
        for key, reg_id, caller in candidates:
            if not self._breaker.allow_request(key):
                errors.append(f"{key}: circuit_open")
                continue
            try:
                res = await retry_transient(caller)
                if not validator(res):
                    raise ValueError("Empty response anomaly from provider")
                ms = round((time.perf_counter() - t0) * 1000, 1)
                self._breaker.record_success(key)
                if reg_id and self._registry is not None:
                    await self._registry.update_health(reg_id, success=True, latency_ms=ms)
                return res, ms
            except Exception as exc:
                empty = "Empty response anomaly" in str(exc)
                action = classify_failure(exc, empty_response=empty)
                self._breaker.record_failure(key, f"{action.category}: {exc}")
                if reg_id and self._registry is not None:
                    await self._registry.update_health(
                        reg_id,
                        success=False,
                        latency_ms=0.0,
                        status=action.next_status,
                        cooldown_seconds=action.cooldown_seconds,
                    )
                errors.append(f"{key}: {exc}")
        raise RuntimeError(f"All $0 REST LLM providers unavailable for {role.value}: {'; '.join(errors)}")

    async def complete(self, system: str, prompt: str, role: AgentRole) -> dict[str, Any]:
        has_private = TrustIsolationPolicy.contains_private_context(system, prompt)
        privacy = self._settings.build_work_privacy_config()
        raw = await self._registry.list_models() if self._registry is not None else []
        cursor = self._rr_cursor
        self._rr_cursor += 1
        ranked = rank_registry_models(
            raw,
            role,
            has_private,
            datetime.now(UTC),
            privacy=privacy,
            policy=self._policy,
            rr_cursor=cursor,
            preferred_id=self._sticky_models.get(role.value),
        )
        if ranked:
            self._sticky_models[role.value] = ranked[0].model_id
        candidates = build_text_candidates(
            models=ranked,
            settings=self._settings,
            has_private=has_private,
            system=system,
            prompt=prompt,
            call_gemini=self._call_gemini,
            call_compat=self._call_openai_compat,
            privacy=privacy,
        )
        res, ms = await self._run_ranked(candidates, role, lambda r: bool(str(r.get("content", "")).strip()))
        res["latency_ms"] = ms
        return res

    async def complete_with_tools(
        self,
        messages: list[LLMMessage],
        tools: list[ToolSpec],
        role: AgentRole,
        on_delta: DeltaCallback | None = None,
    ) -> LLMToolResponse:
        joined = "\n".join(m.content for m in messages if m.content)
        has_private = TrustIsolationPolicy.contains_private_context("", joined)
        privacy = self._settings.build_work_privacy_config()
        raw = await self._registry.list_models() if self._registry is not None else []
        cursor = self._rr_cursor
        self._rr_cursor += 1
        ranked = rank_registry_models(
            raw,
            role,
            has_private,
            datetime.now(UTC),
            require_tools=True,
            privacy=privacy,
            policy=self._policy,
            rr_cursor=cursor,
            preferred_id=self._sticky_models.get(role.value),
        )
        if ranked:
            self._sticky_models[role.value] = ranked[0].model_id
        candidates = build_tool_candidates(
            models=ranked,
            settings=self._settings,
            has_private=has_private,
            messages=messages,
            tools=tools,
            on_delta=on_delta,
            call_gemini=self._call_gemini_tools,
            call_compat=self._call_openai_compat_tools,
            privacy=privacy,
        )
        res, _ms = await self._run_ranked(
            candidates, role, lambda r: bool(r.tool_calls or str(r.content).strip())
        )
        return res

    async def discover_live_free_models(self) -> dict[str, list[str]]:
        return await ModelDiscoveryEngine(self._settings).discover_live_catalog()

    @staticmethod
    def _scrub_messages(messages: list[LLMMessage]) -> list[LLMMessage]:
        return [replace(m, content=redact_secrets(m.content)) if m.content else m for m in messages]

    async def _call_gemini(
        self, system: str, prompt: str, model: str = "gemini-3-flash-preview"
    ) -> dict[str, Any]:
        return await call_gemini_rest(
            self._settings.gemini_api_key, model, redact_secrets(system), redact_secrets(prompt)
        )

    async def _call_openai_compat(
        self, url: str, key: str, model: str, system: str, prompt: str, provider_id: str
    ) -> dict[str, Any]:
        is_local = provider_id in ("ollama", "corporate")
        sys_txt = system if is_local else redact_secrets(system)
        usr_txt = prompt if is_local else redact_secrets(prompt)
        return await call_openai_compat_rest(url, key, model, sys_txt, usr_txt, provider_id)

    async def _call_gemini_tools(
        self,
        messages: list[LLMMessage],
        tools: list[ToolSpec],
        model: str = "gemini-3-flash-preview",
        on_delta: DeltaCallback | None = None,
    ) -> LLMToolResponse:
        safe_msgs = self._scrub_messages(messages)
        if on_delta is not None:
            return await stream_gemini_tools(
                self._settings.gemini_api_key, model, safe_msgs, tools, on_delta=on_delta
            )
        return await call_gemini_tools(self._settings.gemini_api_key, model, safe_msgs, tools)

    async def _call_openai_compat_tools(
        self,
        url: str,
        key: str,
        model: str,
        messages: list[LLMMessage],
        tools: list[ToolSpec],
        provider_id: str,
        on_delta: DeltaCallback | None = None,
    ) -> LLMToolResponse:
        safe_msgs = messages if provider_id in ("ollama", "corporate") else self._scrub_messages(messages)
        if on_delta is not None:
            return await stream_openai_compat_tools(
                url, key, model, safe_msgs, tools, provider_id, on_delta=on_delta
            )
        return await call_openai_compat_tools(url, key, model, safe_msgs, tools, provider_id)
