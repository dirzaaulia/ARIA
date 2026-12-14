"""Pure domain corporate privacy policies for cross-platform safe local & LLM routing."""

from dataclasses import dataclass
from urllib.parse import urlparse

HARD_BLOCKED_WORK_GATEWAYS: frozenset[str] = frozenset()
STRICT_LOCAL_ONLY_GATEWAYS: frozenset[str] = frozenset({"ollama", "corporate"})
DEFAULT_WORK_ALLOWED_PROVIDERS: frozenset[str] = frozenset(
    {
        "gemini",
        "groq",
        "openrouter",
        "nvidia",
        "cloudflare",
        "zai",
        "kilo",
        "opencode",
        "llm7",
        "ollama",
        "corporate",
    }
)
DEFAULT_PROTECTED_BRANCHES: frozenset[str] = frozenset({"main", "master", "develop"})


@dataclass(frozen=True)
class WorkPrivacyConfig:
    enabled: bool = False
    strict_local_only: bool = False
    allowed_providers: frozenset[str] = DEFAULT_WORK_ALLOWED_PROVIDERS
    allowed_models: frozenset[str] = frozenset()
    allowed_mcp_servers: frozenset[str] = frozenset()
    protected_branches: frozenset[str] = DEFAULT_PROTECTED_BRANCHES
    allow_cloud_voice: bool = False
    # Anonymous/stealth gateways (Kilo, OpenCode Zen, LLM7, *stealth* models) have no
    # published data-retention terms, so code never goes to them unless opted in.
    allow_untrusted_stealth: bool = False


def parse_csv_set(raw: str) -> frozenset[str]:
    return frozenset(part.strip().lower() for part in raw.split(",") if part.strip())


def is_local_database_url(database_url: str) -> bool:
    raw = database_url.strip()
    if raw.lower().startswith("sqlite"):
        return True
    parsed = urlparse(raw)
    host = (parsed.hostname or "").strip().lower()
    return host in {"", "localhost", "127.0.0.1", "::1"}


def normalize_gateway_id(gateway_id: str) -> str:
    return gateway_id.strip().lower().removesuffix("-free")


def is_gateway_allowed(
    cfg: WorkPrivacyConfig,
    gateway_id: str,
    model_id: str = "",
    *,
    is_stealth: bool = False,
) -> bool:
    if is_stealth and not cfg.allow_untrusted_stealth:
        return False
    if not cfg.enabled:
        return True
    gw = normalize_gateway_id(gateway_id)
    if gw in HARD_BLOCKED_WORK_GATEWAYS:
        return False
    if cfg.strict_local_only and (is_stealth or gw not in STRICT_LOCAL_ONLY_GATEWAYS):
        return False
    if gw not in cfg.allowed_providers:
        return False
    if cfg.allowed_models and model_id:
        mid = model_id.strip().lower()
        return mid in cfg.allowed_models or f"{gw}:{mid}" in cfg.allowed_models
    return True


def is_acp_allowed(cfg: WorkPrivacyConfig) -> bool:
    """Block external cloud ACP execution when strict_local_only is enforced in work mode."""
    return not (cfg.enabled and cfg.strict_local_only)


def is_mcp_server_allowed(cfg: WorkPrivacyConfig, server_name: str) -> bool:
    """Enforce MCP server allowlist (or deny all in strict offline mode unless allowlisted)."""
    if not cfg.enabled:
        return True
    name = server_name.strip().lower()
    if cfg.allowed_mcp_servers:
        return name in cfg.allowed_mcp_servers
    return not cfg.strict_local_only


def is_protected_branch(cfg: WorkPrivacyConfig, branch_name: str) -> bool:
    return cfg.enabled and branch_name.strip().lower() in cfg.protected_branches
