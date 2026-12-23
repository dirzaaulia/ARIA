"""Application configuration via Pydantic Settings."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from aria.domain.work_privacy import WorkPrivacyConfig, parse_csv_set


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="ARIA_",
        extra="ignore",
    )

    database_url: str = "postgresql://aria:aria_local_dev@127.0.0.1:5433/aria"
    agy_app_data_dir: str = "antigravity-cli"
    agy_binary: str = ""
    api_host: str = "127.0.0.1"
    api_port: int = 8765
    api_token: str = ""
    gateway_tokens: str = ""
    require_auth_on_remote: bool = True
    trusted_proxy_emails: str = ""
    cf_access_team_domain: str = ""
    cf_access_aud: str = ""
    passkey_rp_name: str = "A.R.I.A. Control Plane"
    passkey_max_credentials: int = 8
    session_ttl_days: int = 30
    public_url: str = ""
    cors_origins: str = "http://127.0.0.1:3000,http://localhost:3000,https://aria.dirzaaulia.com"
    worktree_folder_name: str = ".aria-worktrees"
    embed_model_name: str = "BAAI/bge-small-en-v1.5"
    mcp_config_path: str = "mcp_servers.json"
    max_verify_retries: int = 2
    acp_task_timeout_s: float = 600.0
    acp_pool_idle_ttl_s: float = 600.0
    acp_pool_max_warm: int = 1
    agy_profiles: str = ""
    acp_rate_limit_cooldown_s: int = 900
    acp_quota_cooldown_s: int = 3600
    auto_qualify_enabled: bool = True
    auto_qualify_interval_s: int = 900
    auto_qualify_batch_size: int = 24
    routing_policy: str = "hybrid_adaptive"
    native_agent_max_steps: int = 18

    # Corporate Work Privacy Mode & local/whitelisted endpoints
    work_privacy_mode: bool = False
    work_strict_local_only: bool = False
    allowed_providers: str = (
        "gemini,groq,openrouter,nvidia,cloudflare,zai,kilo,opencode,llm7,ollama,corporate"
    )
    allowed_models: str = ""
    allowed_mcp_servers: str = ""
    allowed_workspace_roots: str = ""
    protected_git_branches: str = "main,master,develop"
    allow_cloud_voice_in_work_mode: bool = False
    allow_untrusted_stealth_models: bool = False
    # Optional OTLP/HTTP trace export, e.g. http://localhost:4318/v1/traces. Empty = off.
    otel_exporter_otlp_endpoint: str = ""
    otel_service_name: str = "aria-api"
    ollama_base_url: str = ""
    ollama_models: str = "qwen2.5-coder:14b,qwen2.5-coder:7b"
    corporate_base_url: str = ""
    corporate_api_key: str = ""
    corporate_models: str = ""

    # Non-prefixed $0 Tier A & Tier B provider keys read from environment / .env
    github_token: str = ""
    gemini_api_key: str = ""
    groq_api_key: str = ""
    openrouter_api_key: str = ""
    nvidia_api_key: str = ""
    cloudflare_api_token: str = ""
    cloudflare_account_id: str = ""
    zai_api_key: str = ""
    kilo_api_key: str = ""
    opencode_api_key: str = ""
    llm7_api_key: str = ""

    # Configurable $0 model fallback chains (comma-separated, verified active newest first)
    gemini_models: str = (
        "gemini-3-flash-preview,gemini-3.5-flash-lite,gemini-flash-lite-latest,"
        "gemini-3.8-flash,gemini-4-hydrogen"
    )
    groq_models: str = "openai/gpt-oss-120b,qwen/qwen3.8-27b,openai/gpt-oss-20b"
    openrouter_models: str = (
        "nvidia/nemotron-3-ultra-550b-a55b:free,nvidia/nemotron-3.5-super-vl:free,"
        "nvidia/nemotron-3.5-lightning:free,openrouter/free"
    )

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.strip().lower().startswith("sqlite")

    @property
    def sqlalchemy_async_url(self) -> str:
        if self.database_url.startswith("postgresql://"):
            return self.database_url.replace("postgresql://", "postgresql+asyncpg://", 1)
        if self.database_url.startswith("sqlite:///"):
            return self.database_url.replace("sqlite:///", "sqlite+aiosqlite:///", 1)
        if self.database_url.startswith("sqlite://") and "+aiosqlite" not in self.database_url:
            return self.database_url.replace("sqlite://", "sqlite+aiosqlite://", 1)
        return self.database_url

    @property
    def default_data_dir(self) -> Path:
        d = Path.home() / ".aria"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def is_remote_bind(self) -> bool:
        return self.api_host not in {"127.0.0.1", "localhost", "::1"}

    def build_work_privacy_config(self) -> WorkPrivacyConfig:
        return WorkPrivacyConfig(
            enabled=self.work_privacy_mode,
            strict_local_only=self.work_strict_local_only,
            allowed_providers=parse_csv_set(self.allowed_providers),
            allowed_models=parse_csv_set(self.allowed_models),
            allowed_mcp_servers=parse_csv_set(self.allowed_mcp_servers),
            protected_branches=parse_csv_set(self.protected_git_branches),
            allow_cloud_voice=self.allow_cloud_voice_in_work_mode,
            allow_untrusted_stealth=self.allow_untrusted_stealth_models,
        )

    def parse_allowed_workspace_roots(self) -> tuple[Path, ...]:
        roots: list[Path] = []
        for part in self.allowed_workspace_roots.split(","):
            if part.strip():
                roots.append(Path(part.strip()).expanduser().resolve())
        return tuple(roots)


class ProviderKeys(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    gemini_api_key: str = ""
    groq_api_key: str = ""
    openrouter_api_key: str = ""
    nvidia_api_key: str = ""
    cloudflare_api_token: str = ""
    cloudflare_account_id: str = ""
    zai_api_key: str = ""
    kilo_api_key: str = ""
    opencode_api_key: str = ""
    llm7_api_key: str = ""


_KEY_FIELDS = (
    "gemini_api_key",
    "groq_api_key",
    "openrouter_api_key",
    "nvidia_api_key",
    "cloudflare_api_token",
    "cloudflare_account_id",
    "zai_api_key",
    "kilo_api_key",
    "opencode_api_key",
    "llm7_api_key",
)


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    keys = ProviderKeys()
    for field_name in _KEY_FIELDS:
        if not getattr(s, field_name):
            setattr(s, field_name, getattr(keys, field_name))
    return s
