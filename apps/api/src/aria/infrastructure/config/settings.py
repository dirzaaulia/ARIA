"""Application configuration via Pydantic Settings."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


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
    require_auth_on_remote: bool = True
    trusted_proxy_emails: str = ""
    public_url: str = ""
    cors_origins: str = "http://127.0.0.1:3000,http://localhost:3000"
    worktree_folder_name: str = ".aria-worktrees"
    embed_model_name: str = "BAAI/bge-small-en-v1.5"
    mcp_config_path: str = "mcp_servers.json"
    max_verify_retries: int = 2
    acp_task_timeout_s: float = 600.0

    # Non-prefixed $0 provider keys read from environment / .env
    gemini_api_key: str = ""
    groq_api_key: str = ""
    openrouter_api_key: str = ""

    # Configurable $0 model fallback chains (comma-separated, newest first)
    gemini_models: str = "gemini-3.8-flash,gemini-4-hydrogen,gemini-3-flash-preview"
    groq_models: str = "openai/gpt-oss-120b,qwen/qwen3.8-27b,openai/gpt-oss-20b"
    openrouter_models: str = (
        "nvidia/nemotron-3-ultra-550b-a55b:free,google/gemma-4-31b-it:free,openrouter/free"
    )

    @property
    def sqlalchemy_async_url(self) -> str:
        if self.database_url.startswith("postgresql://"):
            return self.database_url.replace("postgresql://", "postgresql+asyncpg://", 1)
        return self.database_url

    @property
    def default_data_dir(self) -> Path:
        d = Path.home() / ".aria"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def is_remote_bind(self) -> bool:
        return self.api_host not in {"127.0.0.1", "localhost", "::1"}


class ProviderKeys(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    gemini_api_key: str = ""
    groq_api_key: str = ""
    openrouter_api_key: str = ""


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    keys = ProviderKeys()
    if not s.gemini_api_key:
        s.gemini_api_key = keys.gemini_api_key
    if not s.groq_api_key:
        s.groq_api_key = keys.groq_api_key
    if not s.openrouter_api_key:
        s.openrouter_api_key = keys.openrouter_api_key
    return s
