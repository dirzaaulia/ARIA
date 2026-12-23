"""Autonomous Free & Stealth Model Discovery Engine across Tier A & Tier B gateways."""

import logging
from typing import Any

import httpx

from aria.domain.model_registry import ModelLifecycle, ModelTrustTier, RegisteredModel
from aria.domain.ports import ModelRegistryPort
from aria.domain.work_privacy import is_gateway_allowed
from aria.infrastructure.config.settings import Settings
from aria.infrastructure.llm.provider_catalog import (
    GATEWAY_SPECS,
    GatewaySpec,
    classify_trust_tier,
    resolve_gateway_key,
    resolve_gateway_url,
)

logger = logging.getLogger("aria.llm_discovery")


def _infer_capabilities(model_id: str) -> tuple[str, ...]:
    low = model_id.lower()
    caps = ["fallback"]
    if any(k in low for k in ("coder", "code", "flash", "gpt-oss", "qwen", "nemotron", "pickle", "beam")):
        caps.append("coding")
    if any(k in low for k in ("reason", "pro", "hydrogen", "120b", "550b", "nemotron", "pickle", "hermes")):
        caps.append("reasoning")
    if any(k in low for k in ("vl", "vision", "omni")):
        caps.append("vision")
    return tuple(dict.fromkeys(caps))


_NON_LLM_MARKERS = (
    "whisper", "guard", "orpheus", "-tts", "-image", "lyria-",
    "nano-banana", "transcribe", "robotics", "deep-research", "embed",
)
_HF_TOP_FAMILIES = (
    "nemotron-3", "qwen3.8", "qwen4", "gpt-oss-120b",
    "intellect-4", "glm-5.3", "deepseek-v4.1", "gemma-4",
)


def _is_free_entry(gateway_id: str, item: dict[str, Any]) -> bool:
    mid = str(item.get("id", item.get("name", ""))).lower()
    if any(x in mid for x in _NON_LLM_MARKERS):
        return False
    if gateway_id == "gemini":
        if "generateContent" not in item.get("supportedGenerationMethods", []):
            return False
        return any(v in mid for v in ("gemini-3", "gemini-4", "-latest", "gemma-4"))
    if gateway_id == "groq":
        return True
    if gateway_id == "openrouter":
        pricing = item.get("pricing") or {}
        return (
            ":free" in mid
            or "stealth/" in mid
            or (str(pricing.get("prompt")) == "0" and str(pricing.get("completion")) == "0")
        )
    if gateway_id == "kilo":
        pricing = item.get("pricing") or {}
        return (
            ":free" in mid
            or "stealth/" in mid
            or "beam-free" in mid
            or mid == "kilo-auto/free"
            or (str(pricing.get("prompt")) == "0" and str(pricing.get("completion")) == "0")
        )
    if gateway_id == "opencode":
        return mid.endswith("-free") or mid in {"big-pickle", "stealth"} or ":free" in mid
    if gateway_id == "llm7":
        pricing = item.get("pricing") or {}
        return item.get("tier") == "free" or pricing.get("input") == 0
    if gateway_id == "corporate":
        return not (
            mid in {"auto", "auto-with-model", "smart-review", "highlight_review"}
            or mid.startswith("baai/")
        )
    return True


def _extract_model(spec: GatewaySpec, item: dict[str, Any]) -> RegisteredModel:
    raw_id = str(item.get("id") or item.get("name", "")).removeprefix("models/")
    owned_by = str(item.get("owned_by") or "").strip().lower()
    display = str(item.get("displayName") or item.get("name") or raw_id)[:155]
    ctx = item.get("context_length") or item.get("inputTokenLimit")
    if spec.tier == "L":
        auth_mode, acc_type, prio = "local", "local", 90
    elif spec.tier == "C":
        auth_mode, acc_type, prio = "api-key", "free-tier" if owned_by else "corporate", 85
    else:
        auth_mode = "anonymous" if spec.allows_anonymous_chat else "api-key"
        acc_type = "stealth" if "stealth/" in raw_id or raw_id == "big-pickle" else "free-tier"
        prio = 60 if spec.tier == "A" else 40
    gw_status = str(item.get("status") or "").lower()
    bench = item.get("benchmark_score")
    lat = item.get("avg_latency_ms")
    lifecycle = (
        ModelLifecycle.ACTIVE
        if (gw_status == "active" and isinstance(bench, int | float))
        else ModelLifecycle.DISCOVERED
    )
    return RegisteredModel(
        id=f"{spec.id}:{raw_id}",
        provider=f"{spec.name} ({owned_by})" if (spec.tier == "C" and owned_by) else spec.name,
        gateway=spec.id,
        model_id=raw_id,
        display_name=display,
        access_type=acc_type,
        authentication=auth_mode,
        trust_tier=classify_trust_tier(spec, raw_id),
        capabilities=_infer_capabilities(raw_id),
        context_window=int(ctx) if isinstance(ctx, int) else None,
        pricing={"input": 0.0, "output": 0.0},
        status=lifecycle,
        health_score=float(item.get("health_score") or 100.0),
        benchmark_score=float(bench) if isinstance(bench, int | float) else 0.0,
        avg_latency_ms=float(lat) if isinstance(lat, int | float) else 0.0,
        priority=prio,
        discovery_source=f"{spec.id}:catalog",
    )


class ModelDiscoveryEngine:
    """Queries configured and anonymous Tier A/B catalogs for free & stealth models."""

    def __init__(self, settings: Settings, registry: ModelRegistryPort | None = None) -> None:
        self._settings = settings
        self._registry = registry

    async def fetch_gateway(self, client: httpx.AsyncClient, spec: GatewaySpec) -> list[RegisteredModel]:
        privacy = self._settings.build_work_privacy_config()
        spec_stealth = spec.default_trust_tier == ModelTrustTier.UNTRUSTED_STEALTH
        if not is_gateway_allowed(privacy, spec.id, is_stealth=spec_stealth):
            return []
        key = resolve_gateway_key(spec, self._settings)
        base_url = resolve_gateway_url(spec, self._settings)
        if not base_url or (not key and not spec.allows_anonymous_catalog):
            return []

        url = base_url if spec.id == "gemini" else f"{base_url.rstrip('/')}/models"
        headers = (
            {"x-goog-api-key": key}
            if spec.id == "gemini"
            else ({"Authorization": f"Bearer {key}"} if key else {})
        )
        try:
            resp = await client.get(url, headers=headers)
            if resp.status_code != 200:
                return []
            payload = resp.json()
            raw_items = payload.get("models", []) if spec.id == "gemini" else payload.get("data", [])
            models = [_extract_model(spec, item) for item in raw_items if _is_free_entry(spec.id, item)]
            return [
                m
                for m in models
                if is_gateway_allowed(
                    privacy,
                    spec.id,
                    m.model_id,
                    is_stealth=(m.trust_tier == ModelTrustTier.UNTRUSTED_STEALTH),
                )
            ]
        except Exception as exc:
            logger.debug("Discovery skipped %s: %s", spec.id, exc)
            return []

    async def discover_live_catalog(self) -> dict[str, list[str]]:
        catalog: dict[str, list[str]] = {}
        async with httpx.AsyncClient(timeout=15.0) as client:
            for spec in GATEWAY_SPECS:
                items = await self.fetch_gateway(client, spec)
                if items:
                    catalog[spec.id] = [m.model_id for m in items]
        return catalog

    async def discover_all(self) -> dict[str, Any]:
        from dataclasses import replace

        from aria.infrastructure.llm.hf_radar import fetch_hf_trending_radar

        discovered: list[RegisteredModel] = []
        by_gateway: dict[str, int] = {}
        async with httpx.AsyncClient(timeout=15.0) as client:
            for spec in GATEWAY_SPECS:
                items = await self.fetch_gateway(client, spec)
                if items:
                    discovered.extend(items)
                    by_gateway[spec.id] = len(items)
        radar = await fetch_hf_trending_radar([m.model_id for m in discovered], limit=12)
        hf_routes = {r.lower() for item in radar for r in item.get("zero_cost_routes", [])}
        enriched: list[RegisteredModel] = []
        for m in discovered:
            low = m.model_id.lower()
            is_hf = low in hf_routes or any(fam in low for fam in _HF_TOP_FAMILIES)
            if is_hf and "hf_top" not in m.capabilities:
                m = replace(m, capabilities=(*m.capabilities, "hf_top"), priority=m.priority + 15)
            enriched.append(m)
        saved = await self._registry.upsert_many(enriched) if self._registry else len(enriched)
        return {"discovered_total": saved, "by_gateway": by_gateway}
