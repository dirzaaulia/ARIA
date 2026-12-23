"""Ranking and candidate builder helpers for ZeroCostLLMRouter."""

from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from aria.domain.agent_tools import LLMMessage, LLMToolResponse, ToolSpec
from aria.domain.entities import AgentRole
from aria.domain.model_registry import (
    ModelLifecycle,
    ModelTrustTier,
    RegisteredModel,
    RoutingPolicy,
    TrustIsolationPolicy,
    role_to_category,
)
from aria.domain.work_privacy import WorkPrivacyConfig, is_gateway_allowed
from aria.infrastructure.config.settings import Settings
from aria.infrastructure.llm.provider_catalog import (
    GATEWAY_BY_ID,
    GATEWAY_SPECS,
    format_provider_status,
    resolve_gateway_key,
    resolve_gateway_models,
    resolve_gateway_url,
    split_models,
)
from aria.infrastructure.llm.sse_caller import DeltaCallback

format_provider_status = format_provider_status
split_models = split_models


def rank_registry_models(
    models: list[RegisteredModel],
    role: AgentRole,
    has_private: bool,
    now: datetime,
    *,
    require_tools: bool = False,
    privacy: WorkPrivacyConfig | None = None,
    policy: RoutingPolicy = RoutingPolicy.HYBRID_ADAPTIVE,
    rr_cursor: int = 0,
    preferred_id: str | None = None,
) -> list[RegisteredModel]:
    cat = role_to_category(role).value
    eligible: list[RegisteredModel] = []
    for m in models:
        if m.status not in (ModelLifecycle.ACTIVE, ModelLifecycle.QUALIFIED):
            continue
        if not TrustIsolationPolicy.is_allowed(m, has_private):
            continue
        if m.cooldown_until is not None and m.cooldown_until > now:
            continue
        is_stealth = m.trust_tier == ModelTrustTier.UNTRUSTED_STEALTH
        if privacy and not is_gateway_allowed(privacy, m.gateway, m.model_id, is_stealth=is_stealth):
            continue
        eligible.append(m)

    _coding_roles = (
        AgentRole.IMPLEMENTER,
        AgentRole.ANDROID_SPECIALIST,
        AgentRole.TEST_ENGINEER,
        AgentRole.DEBUGGER,
    )
    if require_tools and role in _coding_roles:
        strong = [m for m in eligible if m.benchmark_score >= 65.0]
        if strong:
            eligible = strong

    _gw_boost = {
        "gemini": 30, "groq": 25, "openrouter": 15, "nvidia": 12, "cloudflare": 8, "ollama": 6,
    }
    _smart_markers = (
        "gemini-4", "gemini-3.8", "gemini-3-flash", "gemini-3.5-flash", "gemini-3",
        "gpt-oss-120b", "qwen3.8", "nemotron-3-ultra", "nemotron-3.5", "deepseek", "hermes-4-70b",
    )

    def _score(m: RegisteredModel) -> tuple[float, int, float, int]:
        primary = (
            m.category_scores.get("tool_calling", m.benchmark_score * 0.5)
            if require_tools
            else m.category_scores.get(cat, m.benchmark_score)
        )
        gw_score = _gw_boost.get(m.gateway, 0)
        if m.trust_tier == ModelTrustTier.UNTRUSTED_STEALTH:
            gw_score -= 20
        if "hf_top" in m.capabilities:
            gw_score += 8
        if any(tag in m.model_id.lower() for tag in _smart_markers):
            gw_score += 10
        return (primary, gw_score, m.health_score, m.priority)

    eligible.sort(key=_score, reverse=True)
    if preferred_id:
        eligible.sort(key=lambda m: 0 if m.id == preferred_id or m.model_id == preferred_id else 1)
    if not eligible or policy == RoutingPolicy.SMART_RANK or role in (
        AgentRole.PLANNER, AgentRole.CODE_REVIEWER, AgentRole.SECURITY_REVIEWER
    ):
        return eligible
    if policy == RoutingPolicy.LOWEST_LATENCY:
        eligible.sort(key=lambda m: (m.avg_latency_ms <= 0.0, m.avg_latency_ms, -_score(m)[0]))
        return eligible
    if policy == RoutingPolicy.ROUND_ROBIN:
        shift = rr_cursor % len(eligible)
        return eligible[shift:] + eligible[:shift]
    # HYBRID_ADAPTIVE: rotate top-tier band (within 15 pts of top score) across gateways
    top_score = _score(eligible[0])[0]
    top_band = [m for m in eligible if _score(m)[0] >= top_score - 15.0]
    tail = [m for m in eligible if _score(m)[0] < top_score - 15.0]
    shift = rr_cursor % len(top_band)
    return top_band[shift:] + top_band[:shift] + tail


def static_gateway_entries(
    settings: Settings,
    has_private: bool,
    privacy: WorkPrivacyConfig | None = None,
) -> list[tuple[str, str, str, str, str]]:
    """Returns ordered (cache_key, gateway_id, provider_id, url, model) tuples."""
    entries: list[tuple[str, str, str, str, str]] = []
    prefixed = {"gemini", "groq", "openrouter"}
    ordered_specs = [s for s in GATEWAY_SPECS if s.tier in ("L", "C")] + [
        s for s in GATEWAY_SPECS if s.tier not in ("L", "C")
    ]
    for spec in ordered_specs:
        is_stealth = spec.default_trust_tier == ModelTrustTier.UNTRUSTED_STEALTH
        if has_private and is_stealth:
            continue
        if privacy and not is_gateway_allowed(privacy, spec.id, is_stealth=is_stealth):
            continue
        key, url = resolve_gateway_key(spec, settings), resolve_gateway_url(spec, settings)
        if not url or (not key and not spec.allows_anonymous_chat):
            continue
        pid = f"{spec.id}-free" if spec.id in prefixed else spec.id
        chat_url = "" if spec.id == "gemini" else f"{url.rstrip('/')}/chat/completions"
        for mdl in resolve_gateway_models(spec, settings):
            if privacy and not is_gateway_allowed(privacy, spec.id, mdl, is_stealth=is_stealth):
                continue
            entries.append((f"{pid}:{mdl}", spec.id, pid, chat_url, mdl))
    return entries


def resolve_registry_endpoint(m: RegisteredModel, settings: Settings) -> tuple[str, str, str] | None:
    spec = GATEWAY_BY_ID.get(m.gateway)
    if spec is None:
        return None
    key, url = resolve_gateway_key(spec, settings), resolve_gateway_url(spec, settings)
    if not url or (not key and not spec.allows_anonymous_chat):
        return None
    chat_url = "" if spec.id == "gemini" else f"{url.rstrip('/')}/chat/completions"
    return (spec.id, chat_url, key)


def build_text_candidates(
    *,
    models: list[RegisteredModel],
    settings: Settings,
    has_private: bool,
    system: str,
    prompt: str,
    call_gemini: Callable[[str, str, str], Awaitable[dict[str, Any]]],
    call_compat: Callable[[str, str, str, str, str, str], Awaitable[dict[str, Any]]],
    privacy: WorkPrivacyConfig | None = None,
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
    for ckey, gw_id, pid, chat_url, mdl in static_gateway_entries(settings, has_private, privacy=privacy):
        if f"{gw_id}:{mdl}" in seen or ckey in seen:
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
    privacy: WorkPrivacyConfig | None = None,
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
                    (ckey, m.id, lambda mdl=m.model_id: call_gemini(messages, tools, mdl, on_delta=on_delta))
                )
            else:
                out.append((ckey, m.id, lambda u=chat_url, k=key, mdl=m.model_id, g=gw_id: call_compat(
                    u, k, mdl, messages, tools, g, on_delta=on_delta
                )))
    for ckey, gw_id, pid, chat_url, mdl in static_gateway_entries(settings, has_private, privacy=privacy):
        if f"{gw_id}:{mdl}" in seen or ckey in seen:
            continue
        key = resolve_gateway_key(GATEWAY_BY_ID[gw_id], settings)
        if gw_id == "gemini":
            out.append((ckey, None, lambda m_id=mdl: call_gemini(messages, tools, m_id, on_delta=on_delta)))
        else:
            out.append((ckey, None, lambda u=chat_url, k=key, m_id=mdl, g=pid: call_compat(
                u, k, m_id, messages, tools, g, on_delta=on_delta
            )))
    return out
