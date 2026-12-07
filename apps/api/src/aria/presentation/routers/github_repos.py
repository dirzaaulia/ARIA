"""GitHub PAT authentication and repository listing routes ($0)."""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from aria.presentation.container import AppContainer

router = APIRouter(prefix="/api/github", tags=["GitHub"])
_gh_cli_cache: dict[str, Any] = {"at": 0.0, "tok": ""}
_GH_CLI_TTL_SECONDS = 60.0


class GitHubTokenRequest(BaseModel):
    token: str = Field(..., min_length=1)


def clear_gh_cli_cache() -> None:
    _gh_cli_cache["at"], _gh_cli_cache["tok"] = 0.0, ""


def _read_gh_cli_token() -> str:
    now = time.monotonic()
    if now - float(_gh_cli_cache["at"]) < _GH_CLI_TTL_SECONDS:
        return str(_gh_cli_cache["tok"])
    gh = shutil.which("gh")
    if not gh:
        _gh_cli_cache["at"], _gh_cli_cache["tok"] = now, ""
        return ""
    try:
        res = subprocess.run([gh, "auth", "token"], capture_output=True, text=True, timeout=3.0)
        tok = res.stdout.strip() if res.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        tok = ""
    _gh_cli_cache["at"], _gh_cli_cache["tok"] = now, tok
    return tok


def resolve_github_token(c: AppContainer) -> str:
    direct = (
        c.settings.github_token
        or os.environ.get("ARIA_GITHUB_TOKEN", "")
        or os.environ.get("GITHUB_TOKEN", "")
    ).strip()
    return direct or _read_gh_cli_token()


def _persist_github_token(token: str) -> None:
    os.environ["ARIA_GITHUB_TOKEN"] = token
    os.environ["GITHUB_TOKEN"] = token
    candidates = [Path.home() / ".aria" / "local.env"]
    if Path("/home/ubuntu/aria-api.env").is_file():
        candidates.append(Path("/home/ubuntu/aria-api.env"))
    for env_file in candidates:
        try:
            env_file.parent.mkdir(parents=True, exist_ok=True)
            raw = env_file.read_text(encoding="utf-8", errors="ignore") if env_file.is_file() else ""
            lines = raw.splitlines()
            filtered = [ln for ln in lines if not ln.startswith("ARIA_GITHUB_TOKEN=")]
            filtered.append(f"ARIA_GITHUB_TOKEN={token}")
            env_file.write_text("\n".join(filtered) + "\n", encoding="utf-8")
            if sys.platform != "win32":
                os.chmod(env_file, 0o600)
            break
        except OSError:
            continue


@router.get("/repos")
async def list_github_repos(request: Request) -> dict[str, Any]:
    c: AppContainer = request.app.state.container
    tok = resolve_github_token(c)
    if not tok:
        return {"connected": False, "username": "", "repos": []}
    hdrs = {
        "Authorization": f"Bearer {tok}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "ARIA-ControlPlane/2.0",
    }
    async with httpx.AsyncClient(timeout=15.0, headers=hdrs) as client:
        user_r = await client.get("https://api.github.com/user")
        if user_r.status_code == 401:
            return {"connected": False, "username": "", "repos": []}
        user_r.raise_for_status()
        username = str(user_r.json().get("login", ""))
        repos_r = await client.get("https://api.github.com/user/repos?sort=updated&per_page=60")
        repos_r.raise_for_status()
        items = [
            {
                "id": r["id"],
                "full_name": r["full_name"],
                "name": r["name"],
                "clone_url": r["clone_url"],
                "private": bool(r.get("private", False)),
                "default_branch": r.get("default_branch", "main"),
                "updated_at": r.get("updated_at", ""),
            }
            for r in repos_r.json()
        ]
    return {"connected": True, "username": username, "repos": items}


@router.post("/token")
async def save_github_token(body: GitHubTokenRequest, request: Request) -> dict[str, Any]:
    c: AppContainer = request.app.state.container
    tok = body.token.strip()
    hdrs = {
        "Authorization": f"Bearer {tok}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "ARIA-ControlPlane/2.0",
    }
    async with httpx.AsyncClient(timeout=15.0, headers=hdrs) as client:
        r = await client.get("https://api.github.com/user")
        if r.status_code != 200:
            raise HTTPException(
                status_code=400, detail="Invalid GitHub token (GitHub API rejected credentials)."
            )
        username = str(r.json().get("login", ""))
    c.settings.github_token = tok
    _persist_github_token(tok)
    return {"connected": True, "username": username}
