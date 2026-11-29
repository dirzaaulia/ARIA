"""Zero-cost REST LLM failover router with registry ranking, trust isolation & failure policy."""

import logging
import time
from datetime import UTC, datetime
from typing import Any

from aria.domain.entities import AgentRole
from aria.domain.model_registry import (
    ModelLifecycle,
    RegisteredModel,
    TrustIsolationPolicy,
    role_to_category,
)
from aria.domain.ports import ModelRegistryPort
from aria.infrastructure.config.settings import Settings
from aria.infrastructure.llm.circuit_breaker import ProviderCircuitBreaker, retry_transient
from aria.infrastructure.llm.discovery_engine import ModelDiscoveryEngine
from aria.infrastructure.llm.failure_policy import classify_failure
from aria.infrastructure.llm.http_caller import call_gemini_rest, call_openai_compat_rest
from aria.infrastructure.llm.provider_catalog import (
    GATEWAY_BY_ID,
    GATEWAY_SPECS,
    resolve_gateway_key,
    resolve_gateway_url,
)

logger = logging.getLogger("aria.llm_router")


def _split_models(raw: str) -> list[str]:
    return [m.strip() for m in raw.split(",") if m.strip()]


class ZeroCostLLMRouter:
    """Implements LLMRouterPort across Tier A/B $0 gateways with health & trust isolation."""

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
        chains = {
            "gemini": _split_models(self._settings.gemini_models),
            "groq": _split_models(self._settings.groq_models),
            "openrouter": _split_models(self._settings.openrouter_models),
        }
        out: list[dict[str, Any]] = []
        for spec in GATEWAY_SPECS:
            key = resolve_gateway_key(spec, self._settings)
            configured = bool(key) or spec.allows_anonymous_chat
            models = chains.get(spec.id, list(spec.default_models))
            primary = models[0] if models else ""
            pid = f"{spec.id}-free" if spec.id in chains else spec.id
            snap = self._breaker.snapshot(f"{pid}:{primary}" if primary else pid)
            out.append(
                {
                    "id": pid,
                    "name": spec.name,
                    "tier": spec.tier,
                    "model": " -> ".join(models),
                    "configured": configured,
                    "cost": "$0",
                    "circuit_state": snap["state"],
                    "failures": snap["failures"],
                    "last_error": snap["last_error"],
                }
            )
        return out

    async def complete(self, system: str, prompt: str, role: AgentRole) -> dict[str, Any]:
        errors: list[str] = []
        t0 = time.perf_counter()
        has_private = TrustIsolationPolicy.contains_private_context(system, prompt)
        candidates = await self._select_candidates(system, prompt, role, has_private)

        for key, reg_id, caller in candidates:
            if not self._breaker.allow_request(key):
                errors.append(f"{key}: circuit_open")
                continue
            try:
                res = await retry_transient(caller)
                if not str(res.get("content", "")).strip():
                    raise ValueError("Empty response anomaly from provider")
                ms = round((time.perf_counter() - t0) * 1000, 1)
                self._breaker.record_success(key)
                if reg_id and self._registry is not None:
                    await self._registry.update_health(reg_id, success=True, latency_ms=ms)
                res["latency_ms"] = ms
                return res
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

    async def _select_candidates(
        self, system: str, prompt: str, role: AgentRole, has_private: bool
    ) -> list[tuple[str, str | None, Any]]:
        out: list[tuple[str, str | None, Any]] = []
        seen_keys: set[str] = set()
        if self._registry is not None:
            cat = role_to_category(role).value
            now = datetime.now(UTC)
            models = await self._registry.list_models()
            eligible = [
                m
                for m in models
                if m.status in (ModelLifecycle.ACTIVE, ModelLifecycle.QUALIFIED)
                and TrustIsolationPolicy.is_allowed(m, has_private)
                and (m.cooldown_until is None or m.cooldown_until <= now)
            ]
            eligible.sort(
                key=lambda m: (m.category_scores.get(cat, m.benchmark_score), m.health_score, m.priority),
                reverse=True,
            )
            for m in eligible:
                if caller := self._make_registry_caller(m, system, prompt):
                    ckey = f"{m.gateway}:{m.model_id}"
                    seen_keys.add(ckey)
                    out.append((ckey, m.id, caller))

        for ckey, caller in self._build_static_candidates(system, prompt, has_private):
            if ckey not in seen_keys:
                out.append((ckey, None, caller))
        return out

    def _make_registry_caller(self, m: RegisteredModel, system: str, prompt: str) -> Any:
        spec = GATEWAY_BY_ID.get(m.gateway)
        if spec is None:
            return None
        key = resolve_gateway_key(spec, self._settings)
        url = resolve_gateway_url(spec, self._settings)
        if not url or (not key and not spec.allows_anonymous_chat):
            return None
        if spec.id == "gemini":
            return lambda mdl=m.model_id: self._call_gemini(system, prompt, mdl)
        chat_url = f"{url.rstrip('/')}/chat/completions"
        return lambda u=chat_url, k=key, mdl=m.model_id, g=spec.id: (
            self._call_openai_compat(u, k, mdl, system, prompt, g)
        )

    def _build_static_candidates(self, system: str, prompt: str, has_private: bool) -> list[tuple[str, Any]]:
        out: list[tuple[str, Any]] = []
        if self._settings.gemini_api_key:
            for m in _split_models(self._settings.gemini_models):
                out.append((f"gemini-free:{m}", lambda mdl=m: self._call_gemini(system, prompt, mdl)))
        if self._settings.groq_api_key:
            for m in _split_models(self._settings.groq_models):
                out.append(
                    (
                        f"groq-free:{m}",
                        lambda mdl=m: self._call_openai_compat(
                            "https://api.groq.com/openai/v1/chat/completions",
                            self._settings.groq_api_key,
                            mdl,
                            system,
                            prompt,
                            "groq-free",
                        ),
                    )
                )
        if self._settings.openrouter_api_key:
            for m in _split_models(self._settings.openrouter_models):
                out.append(
                    (
                        f"openrouter-free:{m}",
                        lambda mdl=m: self._call_openai_compat(
                            "https://openrouter.ai/api/v1/chat/completions",
                            self._settings.openrouter_api_key,
                            mdl,
                            system,
                            prompt,
                            "openrouter-free",
                        ),
                    )
                )
        for spec in GATEWAY_SPECS:
            if spec.id in {"gemini", "groq", "openrouter"}:
                continue
            if has_private and spec.default_trust_tier.value == "untrusted_stealth":
                continue
            key, url = resolve_gateway_key(spec, self._settings), resolve_gateway_url(spec, self._settings)
            if not url or (not key and not spec.allows_anonymous_chat):
                continue
            chat_url = f"{url.rstrip('/')}/chat/completions"
            for m in spec.default_models:
                out.append(
                    (
                        f"{spec.id}:{m}",
                        lambda u=chat_url, k=key, mdl=m, g=spec.id: (
                            self._call_openai_compat(u, k, mdl, system, prompt, g)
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
