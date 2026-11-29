"""Ranking and candidate builder helpers for ZeroCostLLMRouter."""

from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from aria.domain.agent_tools import LLMMessage, LLMToolResponse, ToolSpec
from aria.domain.entities import AgentRole
from aria.domain.model_registry import (
    ModelLifecycle,
    RegisteredModel,
    TrustIsolationPolicy,
    role_to_category,
)
from aria.infrastructure.config.settings import Settings
from aria.infrastructure.llm.provider_catalog import (
    GATEWAY_BY_ID,
    GATEWAY_SPECS,
    resolve_gateway_key,
    resolve_gateway_url,
)
from aria.infrastructure.llm.sse_caller import DeltaCallback


def split_models(raw: str) -> list[str]:
    return [m.strip() for m in raw.split(",") if m.strip()]


def rank_registry_models(
    models: list[RegisteredModel],
    role: AgentRole,
    has_private: bool,
    now: datetime,
    *,
    require_tools: bool = False,
) -> list[RegisteredModel]:
    cat = role_to_category(role).value
    eligible = [
        m
        for m in models
        if m.status in (ModelLifecycle.ACTIVE, ModelLifecycle.QUALIFIED)
        and TrustIsolationPolicy.is_allowed(m, has_private)
        and (m.cooldown_until is None or m.cooldown_until <= now)
    ]

    def _score(m: RegisteredModel) -> tuple[float, float, int]:
        if require_tools:
            primary = m.category_scores.get("tool_calling", m.benchmark_score * 0.5)
        else:
            primary = m.category_scores.get(cat, m.benchmark_score)
        return (primary, m.health_score, m.priority)

    eligible.sort(key=_score, reverse=True)
    return eligible


def static_gateway_entries(
    settings: Settings, has_private: bool
) -> list[tuple[str, str, str, str, str]]:
    """Returns ordered (cache_key, gateway_id, provider_id, url, model) tuples."""
    entries: list[tuple[str, str, str, str, str]] = []
    if settings.gemini_api_key:
        for m in split_models(settings.gemini_models):
            entries.append((f"gemini-free:{m}", "gemini", "gemini-free", "", m))
    if settings.groq_api_key:
        for m in split_models(settings.groq_models):
            entries.append(
                (f"groq-free:{m}", "groq", "groq-free", "https://api.groq.com/openai/v1/chat/completions", m)
            )
    if settings.openrouter_api_key:
        for m in split_models(settings.openrouter_models):
            entries.append(
                (
                    f"openrouter-free:{m}",
                    "openrouter",
                    "openrouter-free",
                    "https://openrouter.ai/api/v1/chat/completions",
                    m,
                )
            )
    for spec in GATEWAY_SPECS:
        if spec.id in {"gemini", "groq", "openrouter"}:
            continue
        if has_private and spec.default_trust_tier.value == "untrusted_stealth":
            continue
        key, url = resolve_gateway_key(spec, settings), resolve_gateway_url(spec, settings)
        if not url or (not key and not spec.allows_anonymous_chat):
            continue
        chat_url = f"{url.rstrip('/')}/chat/completions"
        for m in spec.default_models:
            entries.append((f"{spec.id}:{m}", spec.id, spec.id, chat_url, m))
    return entries


def resolve_registry_endpoint(m: RegisteredModel, settings: Settings) -> tuple[str, str, str] | None:
    spec = GATEWAY_BY_ID.get(m.gateway)
    if spec is None:
        return None
    key = resolve_gateway_key(spec, settings)
    url = resolve_gateway_url(spec, settings)
    if not url or (not key and not spec.allows_anonymous_chat):
        return None
    chat_url = "" if spec.id == "gemini" else f"{url.rstrip('/')}/chat/completions"
    return (spec.id, chat_url, key)


def format_provider_status(settings: Settings, breaker: Any) -> list[dict[str, Any]]:
    chains = {
        "gemini": split_models(settings.gemini_models),
        "groq": split_models(settings.groq_models),
        "openrouter": split_models(settings.openrouter_models),
    }
    out: list[dict[str, Any]] = []
    for spec in GATEWAY_SPECS:
        key = resolve_gateway_key(spec, settings)
        configured = bool(key) or spec.allows_anonymous_chat
        models = chains.get(spec.id, list(spec.default_models))
        primary = models[0] if models else ""
        pid = f"{spec.id}-free" if spec.id in chains else spec.id
        snap = breaker.snapshot(f"{pid}:{primary}" if primary else pid)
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


def build_text_candidates(
    *,
    models: list[RegisteredModel],
    settings: Settings,
    has_private: bool,
    system: str,
    prompt: str,
    call_gemini: Callable[[str, str, str], Awaitable[dict[str, Any]]],
    call_compat: Callable[[str, str, str, str, str, str], Awaitable[dict[str, Any]]],
) -> list[tuple[str, str | None, Callable[[], Awaitable[dict[str, Any]]]]]:
    out: list[tuple[str, str | None, Callable[[], Awaitable[dict[str, Any]]]]] = []
    seen: set[str] = set()
    for m in models:
        if ep := resolve_registry_endpoint(m, settings):
            gw_id, chat_url, key = ep
            ckey = f"{m.gateway}:{m.model_id}"
            seen.add(ckey)
            if gw_id == "gemini":
                out.append((ckey, m.id, lambda mdl=m.model_id: call_gemini(system, prompt, mdl)))
            else:
                out.append(
                    (
                        ckey,
                        m.id,
                        lambda u=chat_url, k=key, mdl=m.model_id, g=gw_id: call_compat(
                            u, k, mdl, system, prompt, g
                        ),
                    )
                )
    for ckey, gw_id, pid, chat_url, mdl in static_gateway_entries(settings, has_private):
        if ckey in seen:
            continue
        key = resolve_gateway_key(GATEWAY_BY_ID[gw_id], settings)
        if gw_id == "gemini":
            out.append((ckey, None, lambda m_id=mdl: call_gemini(system, prompt, m_id)))
        else:
            out.append(
                (
                    ckey,
                    None,
                    lambda u=chat_url, k=key, m_id=mdl, g=pid: call_compat(u, k, m_id, system, prompt, g),
                )
            )
    return out


def build_tool_candidates(
    *,
    models: list[RegisteredModel],
    settings: Settings,
    has_private: bool,
    messages: list[LLMMessage],
    tools: list[ToolSpec],
    on_delta: DeltaCallback | None,
    call_gemini: Callable[..., Awaitable[LLMToolResponse]],
    call_compat: Callable[..., Awaitable[LLMToolResponse]],
) -> list[tuple[str, str | None, Callable[[], Awaitable[LLMToolResponse]]]]:
    out: list[tuple[str, str | None, Callable[[], Awaitable[LLMToolResponse]]]] = []
    seen: set[str] = set()
    for m in models:
        if ep := resolve_registry_endpoint(m, settings):
            gw_id, chat_url, key = ep
            ckey = f"{m.gateway}:{m.model_id}"
            seen.add(ckey)
            if gw_id == "gemini":
                out.append(
                    (
                        ckey,
                        m.id,
                        lambda mdl=m.model_id: call_gemini(messages, tools, mdl, on_delta=on_delta),
                    )
                )
            else:
                out.append(
                    (
                        ckey,
                        m.id,
                        lambda u=chat_url, k=key, mdl=m.model_id, g=gw_id: call_compat(
                            u, k, mdl, messages, tools, g, on_delta=on_delta
                        ),
                    )
                )
    for ckey, gw_id, pid, chat_url, mdl in static_gateway_entries(settings, has_private):
        if ckey in seen:
            continue
        key = resolve_gateway_key(GATEWAY_BY_ID[gw_id], settings)
        if gw_id == "gemini":
            out.append((ckey, None, lambda m_id=mdl: call_gemini(messages, tools, m_id, on_delta=on_delta)))
        else:
            out.append(
                (
                    ckey,
                    None,
                    lambda u=chat_url, k=key, m_id=mdl, g=pid: call_compat(
                        u, k, m_id, messages, tools, g, on_delta=on_delta
                    ),
                )
            )
    return out
