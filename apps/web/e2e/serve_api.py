"""Start an isolated ARIA API for E2E: temp HOME, temp SQLite, mock LLM only."""

import os
import shutil
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

SANDBOX = Path(tempfile.gettempdir()) / "aria-e2e"
PROVIDER_KEYS = (
    "GEMINI", "GROQ", "OPENROUTER", "NVIDIA", "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID",
    "ZAI", "KILO", "OPENCODE", "LLM7", "GITHUB_TOKEN",
)


def _force_remove(func: Callable[[str], object], path: str, _exc: BaseException) -> None:
    os.chmod(path, stat.S_IWRITE)  # git objects are read-only on Windows
    func(path)


def main() -> None:
    if SANDBOX.exists():
        shutil.rmtree(SANDBOX, onexc=_force_remove)
    workspace = SANDBOX / "ws" / "demo"
    home = SANDBOX / "home"
    workspace.mkdir(parents=True)
    home.mkdir()
    for args in (
        ["init", "-b", "main"],
        ["config", "user.email", "e2e@example.test"],
        ["config", "user.name", "e2e"],
        ["commit", "--allow-empty", "-m", "init"],
    ):
        subprocess.run(["git", *args], cwd=workspace, check=True, capture_output=True)

    # Never let real credentials from the developer's shell reach the test server.
    for name in PROVIDER_KEYS:
        os.environ.pop(name, None)
        os.environ.pop(f"{name}_API_KEY", None)
        os.environ.pop(f"ARIA_{name}_API_KEY", None)
    os.environ.update(
        HOME=str(home),
        USERPROFILE=str(home),
        ARIA_DATABASE_URL=f"sqlite:///{(SANDBOX / 'e2e.db').as_posix()}",
        ARIA_API_TOKEN="",
        ARIA_REQUIRE_AUTH_ON_REMOTE="false",
        ARIA_ALLOWED_WORKSPACE_ROOTS=str(SANDBOX / "ws"),
        ARIA_AUTO_QUALIFY_ENABLED="false",
        ARIA_WORK_PRIVACY_MODE="true",
        ARIA_ALLOWED_PROVIDERS="corporate",
        ARIA_CORPORATE_BASE_URL=f"http://127.0.0.1:{os.environ.get('MOCK_LLM_PORT', '8799')}/v1",
        ARIA_CORPORATE_API_KEY="e2e-test-key",
        ARIA_CORPORATE_MODELS="mock-model",
    )
    os.chdir(SANDBOX)  # no .env from the repository is picked up here

    import uvicorn

    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8798
    uvicorn.run("aria.presentation.main:app", host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
