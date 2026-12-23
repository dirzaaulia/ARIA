"""Local, Corporate & Tier A/B $0 LLM gateway catalog and trust/privacy helpers."""

from dataclasses import dataclass
from typing import Any

from aria.domain.model_registry import ModelTrustTier
from aria.domain.work_privacy import is_gateway_allowed
from aria.infrastructure.config.settings import Settings

_STEALTH_MARKERS = (
    "stealth/",
    "big-pickle",
    "beam-free",
    "glyph-cluster",
    "space-bunny",
    "cat-jam",
    "missingno",
    "-alpha",
)


@dataclass(frozen=True)
class GatewaySpec:
    id: str
    name: str
    base_url: str
    tier: str
    api_key_attr: str
    allows_anonymous_catalog: bool = False
    allows_anonymous_chat: bool = False
    default_trust_tier: ModelTrustTier = ModelTrustTier.TRUSTED
    default_models: tuple[str, ...] = ()


GATEWAY_SPECS: tuple[GatewaySpec, ...] = (
    GatewaySpec(
        "gemini",
        "Google AI Studio (Free Tier)",
        "https://generativelanguage.googleapis.com/v1beta/models",
        "A",
        "gemini_api_key",
        default_models=(
            "gemini-3-flash-preview",
            "gemini-3.5-flash-lite",
            "gemini-flash-lite-latest",
            "gemini-3.8-flash",
            "gemini-4-hydrogen",
        ),
    ),
    GatewaySpec(
        "groq",
        "Groq Cloud (Free Tier)",
        "https://api.groq.com/openai/v1",
        "A",
        "groq_api_key",
        default_models=("openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"),
    ),
    GatewaySpec(
        "openrouter",
        "OpenRouter (:free & Stealth)",
        "https://openrouter.ai/api/v1",
        "A",
        "openrouter_api_key",
        default_models=(
            "nvidia/nemotron-3-ultra-550b-a55b:free",
            "nvidia/nemotron-3.5-super-vl:free",
            "nvidia/nemotron-3.5-lightning:free",
            "openrouter/free",
        ),
    ),
    GatewaySpec(
        "nvidia",
        "NVIDIA Build / NIM",
        "https://integrate.api.nvidia.com/v1",
        "A",
        "nvidia_api_key",
        default_models=("qwen/qwen2.5-coder-32b-instruct", "meta/llama-3.3-70b-instruct"),
    ),
    GatewaySpec(
        "cloudflare",
        "Cloudflare Workers AI",
        "https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1",
        "A",
        "cloudflare_api_token",
        default_models=("@cf/meta/llama-3.3-70b-instruct-fp8-fast",),
    ),
    GatewaySpec(
        "zai",
        "Z.ai / GLM",
        "https://api.z.ai/api/paas/v4",
        "A",
        "zai_api_key",
        default_models=("glm-4.5-flash",),
    ),
    GatewaySpec(
        "kilo",
        "Kilo AI Gateway",
        "https://ai-gateway.kilo.ai/api/v1",
        "B",
        "kilo_api_key",
        allows_anonymous_catalog=True,
        default_trust_tier=ModelTrustTier.UNTRUSTED_STEALTH,
        default_models=("kilo-auto/free", "reflection/beam-free", "stealth/glyph-cluster"),
    ),
    GatewaySpec(
        "opencode",
        "OpenCode Zen",
        "https://opencode.ai/zen/v1",
        "B",
        "opencode_api_key",
        allows_anonymous_catalog=True,
        default_trust_tier=ModelTrustTier.UNTRUSTED_STEALTH,
        default_models=("big-pickle", "mimo-v2.6-flash-free", "deepseek-v4.1-flash-free"),
    ),
    GatewaySpec(
        "llm7",
        "LLM7.io",
        "https://api.llm7.io/v1",
        "B",
        "llm7_api_key",
        allows_anonymous_catalog=True,
        allows_anonymous_chat=True,
        default_trust_tier=ModelTrustTier.UNTRUSTED_STEALTH,
        default_models=("default",),
    ),
    GatewaySpec(
        "ollama",
        "Local Ollama / LM Studio ($0 Offline)",
        "{ollama_base_url}",
        "L",
        "",
        allows_anonymous_catalog=True,
        allows_anonymous_chat=True,
        default_models=("qwen2.5-coder:14b", "qwen2.5-coder:7b"),
    ),
    GatewaySpec(
        "corporate",
        "Corporate OpenAI-Compatible Gateway",
        "{corporate_base_url}",
        "C",
        "corporate_api_key",
        default_models=(),
    ),
)

GATEWAY_BY_ID: dict[str, GatewaySpec] = {s.id: s for s in GATEWAY_SPECS}


def split_models(raw: str) -> list[str]:
    return [m.strip() for m in raw.split(",") if m.strip()]


def resolve_gateway_url(spec: GatewaySpec, settings: Settings) -> str:
    if "{ollama_base_url}" in spec.base_url:
        return settings.ollama_base_url.strip().rstrip("/")
    if "{corporate_base_url}" in spec.base_url:
        return settings.corporate_base_url.strip().rstrip("/")
    if "{account_id}" in spec.base_url:
        acct = settings.cloudflare_account_id.strip()
        return spec.base_url.replace("{account_id}", acct) if acct else ""
    return spec.base_url


def resolve_gateway_key(spec: GatewaySpec, settings: Settings) -> str:
    if not spec.api_key_attr:
        return ""
    return str(getattr(settings, spec.api_key_attr, "") or "").strip()


def resolve_gateway_models(spec: GatewaySpec, settings: Settings) -> list[str]:
    attr_map = {
        "ollama": "ollama_models",
        "corporate": "corporate_models",
        "gemini": "gemini_models",
        "groq": "groq_models",
        "openrouter": "openrouter_models",
    }
    if (attr := attr_map.get(spec.id)) and (vals := split_models(str(getattr(settings, attr, "")))):
        return vals
    return list(spec.default_models)


def classify_trust_tier(spec: GatewaySpec, model_id: str) -> ModelTrustTier:
    low = model_id.lower()
    if spec.default_trust_tier == ModelTrustTier.UNTRUSTED_STEALTH:
        return ModelTrustTier.UNTRUSTED_STEALTH
    if any(marker in low for marker in _STEALTH_MARKERS):
        return ModelTrustTier.UNTRUSTED_STEALTH
    return ModelTrustTier.TRUSTED


def format_provider_status(settings: Settings, breaker: Any) -> list[dict[str, Any]]:
    privacy = settings.build_work_privacy_config()
    prefixed = {"gemini", "groq", "openrouter"}
    out: list[dict[str, Any]] = []
    for spec in GATEWAY_SPECS:
        url = resolve_gateway_url(spec, settings)
        key = resolve_gateway_key(spec, settings)
        configured = bool(url) and (bool(key) or spec.allows_anonymous_chat)
        models = resolve_gateway_models(spec, settings)
        primary = models[0] if models else ""
        pid = f"{spec.id}-free" if spec.id in prefixed else spec.id
        snap = breaker.snapshot(f"{pid}:{primary}" if primary else pid)
        is_stealth = spec.default_trust_tier == ModelTrustTier.UNTRUSTED_STEALTH
        allowed = is_gateway_allowed(privacy, spec.id, is_stealth=is_stealth)
        block_reason = (
            "stealth_off"
            if (is_stealth and not privacy.allow_untrusted_stealth)
            else ("work_mode" if not allowed else "")
        )
        out.append(
            {
                "id": pid,
                "name": spec.name,
                "tier": spec.tier,
                "model": " -> ".join(models) or ("(configured)" if configured else "unconfigured"),
                "configured": configured,
                "cost": "Company" if spec.id == "corporate" else "$0",
                "circuit_state": snap["state"],
                "failures": snap["failures"],
                "last_error": snap["last_error"],
                "privacy_blocked": not allowed,
                "block_reason": block_reason,
            }
        )
    return out
