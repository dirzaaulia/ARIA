"""Zero-cost REST LLM failover router with registry ranking, tool-calling & trust isolation."""

import logging
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from aria.domain.agent_tools import LLMMessage, LLMToolResponse, ToolSpec
from aria.domain.entities import AgentRole
from aria.domain.model_registry import TrustIsolationPolicy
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
from aria.infrastructure.llm.provider_catalog import GATEWAY_BY_ID, resolve_gateway_key
from aria.infrastructure.llm.router_helpers import (
    format_provider_status,
    rank_registry_models,
    resolve_registry_endpoint,
    static_gateway_entries,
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

    def provider_status(self) -> list[dict[str, Any]]:
        return format_provider_status(self._settings, self._breaker)

    async def _run_ranked(
        self,
        candidates: list[tuple[str, str | None, Callable[[], Awaitable[Any]]]],
        role: AgentRole,
        validator: Callable[[Any], bool],
    ) -> Any:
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
        candidates = await self._select_text_candidates(system, prompt, role, has_private)
        res, ms = await self._run_ranked(
            candidates, role, lambda r: bool(str(r.get("content", "")).strip())
        )
        res["latency_ms"] = ms
        return res

    async def complete_with_tools(
        self,
        messages: list[LLMMessage],
        tools: list[ToolSpec],
        role: AgentRole,
    ) -> LLMToolResponse:
        joined = "\n".join(m.content for m in messages if m.content)
        has_private = TrustIsolationPolicy.contains_private_context("", joined)
        candidates = await self._select_tool_candidates(messages, tools, role, has_private)
        res, _ms = await self._run_ranked(
            candidates, role, lambda r: bool(r.tool_calls or str(r.content).strip())
        )
        return res

    async def _select_text_candidates(
        self, system: str, prompt: str, role: AgentRole, has_private: bool
    ) -> list[tuple[str, str | None, Callable[[], Awaitable[dict[str, Any]]]]]:
        out: list[tuple[str, str | None, Callable[[], Awaitable[dict[str, Any]]]]] = []
        seen: set[str] = set()
        if self._registry is not None:
            models = rank_registry_models(
                await self._registry.list_models(), role, has_private, datetime.now(UTC)
            )
            for m in models:
                if ep := resolve_registry_endpoint(m, self._settings):
                    gw_id, chat_url, key = ep
                    ckey = f"{m.gateway}:{m.model_id}"
                    seen.add(ckey)
                    if gw_id == "gemini":
                        out.append(
                            (ckey, m.id, lambda mdl=m.model_id: self._call_gemini(system, prompt, mdl))
                        )
                    else:
                        out.append(
                            (
                                ckey,
                                m.id,
                                lambda u=chat_url, k=key, mdl=m.model_id, g=gw_id: self._call_openai_compat(
                                    u, k, mdl, system, prompt, g
                                ),
                            )
                        )
        for ckey, gw_id, pid, chat_url, mdl in static_gateway_entries(self._settings, has_private):
            if ckey in seen:
                continue
            key = resolve_gateway_key(GATEWAY_BY_ID[gw_id], self._settings)
            if gw_id == "gemini":
                out.append((ckey, None, lambda m_id=mdl: self._call_gemini(system, prompt, m_id)))
            else:
                out.append(
                    (
                        ckey,
                        None,
                        lambda u=chat_url, k=key, m_id=mdl, g=pid: self._call_openai_compat(
                            u, k, m_id, system, prompt, g
                        ),
                    )
                )
        return out

    async def _select_tool_candidates(
        self,
        messages: list[LLMMessage],
        tools: list[ToolSpec],
        role: AgentRole,
        has_private: bool,
    ) -> list[tuple[str, str | None, Callable[[], Awaitable[LLMToolResponse]]]]:
        out: list[tuple[str, str | None, Callable[[], Awaitable[LLMToolResponse]]]] = []
        seen: set[str] = set()
        if self._registry is not None:
            models = rank_registry_models(
                await self._registry.list_models(), role, has_private, datetime.now(UTC), require_tools=True
            )
            for m in models:
                if ep := resolve_registry_endpoint(m, self._settings):
                    gw_id, chat_url, key = ep
                    ckey = f"{m.gateway}:{m.model_id}"
                    seen.add(ckey)
                    if gw_id == "gemini":
                        out.append(
                            (ckey, m.id, lambda mdl=m.model_id: self._call_gemini_tools(messages, tools, mdl))
                        )
                    else:
                        out.append(
                            (
                                ckey,
                                m.id,
                                lambda u=chat_url, k=key, mdl=m.model_id, g=gw_id: (
                                    self._call_openai_compat_tools(u, k, mdl, messages, tools, g)
                                ),
                            )
                        )
        for ckey, gw_id, pid, chat_url, mdl in static_gateway_entries(self._settings, has_private):
            if ckey in seen:
                continue
            key = resolve_gateway_key(GATEWAY_BY_ID[gw_id], self._settings)
            if gw_id == "gemini":
                out.append((ckey, None, lambda m_id=mdl: self._call_gemini_tools(messages, tools, m_id)))
            else:
                out.append(
                    (
                        ckey,
                        None,
                        lambda u=chat_url, k=key, m_id=mdl, g=pid: self._call_openai_compat_tools(
                            u, k, m_id, messages, tools, g
                        ),
                    )
                )
        return out

    async def discover_live_free_models(self) -> dict[str, list[str]]:
        return await ModelDiscoveryEngine(self._settings).discover_live_catalog()

    async def _call_gemini(
        self, system: str, prompt: str, model: str = "gemini-3-flash-preview"
    ) -> dict[str, Any]:
        return await call_gemini_rest(self._settings.gemini_api_key, model, system, prompt)

    async def _call_openai_compat(
        self, url: str, key: str, model: str, system: str, prompt: str, provider_id: str
    ) -> dict[str, Any]:
        return await call_openai_compat_rest(url, key, model, system, prompt, provider_id)

    async def _call_gemini_tools(
        self, messages: list[LLMMessage], tools: list[ToolSpec], model: str = "gemini-3-flash-preview"
    ) -> LLMToolResponse:
        return await call_gemini_tools(self._settings.gemini_api_key, model, messages, tools)

    async def _call_openai_compat_tools(
        self,
        url: str,
        key: str,
        model: str,
        messages: list[LLMMessage],
        tools: list[ToolSpec],
        provider_id: str,
    ) -> LLMToolResponse:
        return await call_openai_compat_tools(url, key, model, messages, tools, provider_id)
