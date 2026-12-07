"""One-click GitHub Pull Request creation from an isolated conversation worktree."""

import asyncio
import base64
import re
import shutil
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from aria.presentation.container import AppContainer
from aria.presentation.routers.github_repos import resolve_github_token

router = APIRouter(prefix="/api/conversations", tags=["GitHub PR"])
_GH_REMOTE_RE = re.compile(r"github\.com[:/](?P<owner>[^/]+)/(?P<repo>[^/]+?)(?:\.git)?/?$")


class CreatePRRequest(BaseModel):
    title: str = ""
    body: str = "Automated PR created from A.R.I.A. Control Plane worktree."
    base_branch: str = ""


async def _exec(cwd: Path, *cmd: str) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(cwd),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    out, _ = await asyncio.wait_for(proc.communicate(), timeout=30.0)
    return int(proc.returncode or 0), out.decode(errors="ignore").strip()


def _parse_github_owner_repo(remote_url: str) -> tuple[str, str] | None:
    match = _GH_REMOTE_RE.search(remote_url.strip())
    if not match:
        return None
    return match.group("owner"), match.group("repo")


async def _create_pr_via_rest(
    wt: Path, token: str, branch: str, title: str, pr_body: str, base_branch: str
) -> dict[str, Any]:
    rc_url, remote_url = await _exec(wt, "git", "remote", "get-url", "origin")
    parsed = _parse_github_owner_repo(remote_url) if rc_url == 0 else None
    if parsed is None:
        raise HTTPException(status_code=400, detail="Origin remote is not a valid GitHub repository URL.")
    owner, repo = parsed

    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    rc_push, push_out = await _exec(
        wt, "git", "-c", f"http.extraheader=Authorization: Basic {basic}", "push", "-u", "origin", branch
    )
    if rc_push != 0:
        raise HTTPException(status_code=400, detail=f"git push failed: {push_out}")

    hdrs = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "ARIA-ControlPlane/2.0",
    }
    async with httpx.AsyncClient(timeout=20.0, headers=hdrs) as client:
        base = base_branch.strip()
        if not base:
            repo_r = await client.get(f"https://api.github.com/repos/{owner}/{repo}")
            if repo_r.status_code != 200:
                raise HTTPException(status_code=400, detail="Failed to inspect repository base branch.")
            base = str(repo_r.json().get("default_branch", "main"))
        pr_r = await client.post(
            f"https://api.github.com/repos/{owner}/{repo}/pulls",
            json={"title": title, "head": branch, "base": base, "body": pr_body},
        )
        if pr_r.status_code not in (200, 201):
            raise HTTPException(status_code=400, detail=f"GitHub PR API failed: {pr_r.text[:200]}")
        pr_url = str(pr_r.json().get("html_url", ""))
    return {"created": True, "branch": branch, "pr_url": pr_url, "title": title}


@router.post("/{conversation_id}/pr")
async def create_github_pr(conversation_id: str, body: CreatePRRequest, request: Request) -> dict[str, Any]:
    c: AppContainer = request.app.state.container
    conv = await c.conversation_repo.get_conversation(conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if not conv.worktree_path or not conv.worktree_branch:
        raise HTTPException(status_code=400, detail="Conversation has no isolated worktree branch.")

    wt = Path(conv.worktree_path)
    title = body.title.strip() or conv.title or f"feat: {conv.worktree_branch}"
    pr_body = body.body.strip() or title
    await _exec(wt, "git", "add", "-A")
    await _exec(wt, "git", "commit", "-m", title)

    gh = shutil.which("gh")
    if gh:
        rc_auth, _ = await _exec(wt, gh, "auth", "status")
        if rc_auth == 0:
            rc_push, push_out = await _exec(wt, "git", "push", "-u", "origin", conv.worktree_branch)
            if rc_push != 0:
                raise HTTPException(status_code=400, detail=f"git push failed: {push_out}")
            pr_cmd = [gh, "pr", "create", "--title", title, "--body", pr_body]
            if body.base_branch.strip():
                pr_cmd.extend(["--base", body.base_branch.strip()])
            rc_pr, pr_out = await _exec(wt, *pr_cmd)
            if rc_pr != 0:
                raise HTTPException(status_code=400, detail=f"gh pr create failed: {pr_out}")
            return {
                "created": True,
                "branch": conv.worktree_branch,
                "pr_url": pr_out.splitlines()[-1].strip(),
            }

    tok = resolve_github_token(c)
    if not tok:
        raise HTTPException(
            status_code=400, detail="GitHub is not connected. Run `gh auth login` or save a GitHub token."
        )
    return await _create_pr_via_rest(wt, tok, conv.worktree_branch, title, pr_body, body.base_branch)
