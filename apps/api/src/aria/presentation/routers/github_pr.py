"""One-click GitHub Pull Request creation from an isolated conversation worktree."""

import asyncio
import shutil
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from aria.presentation.container import AppContainer

router = APIRouter(prefix="/api/conversations", tags=["GitHub PR"])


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


@router.post("/{conversation_id}/pr")
async def create_github_pr(conversation_id: str, body: CreatePRRequest, request: Request) -> dict[str, Any]:
    c: AppContainer = request.app.state.container
    conv = await c.conversation_repo.get_conversation(conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if not conv.worktree_path or not conv.worktree_branch:
        raise HTTPException(status_code=400, detail="Conversation has no isolated worktree branch.")
    gh = shutil.which("gh")
    if not gh:
        raise HTTPException(status_code=400, detail="GitHub CLI (`gh`) is not installed on this host.")

    wt = Path(conv.worktree_path)
    rc_auth, auth_out = await _exec(wt, gh, "auth", "status")
    if rc_auth != 0:
        raise HTTPException(status_code=400, detail=f"Run `gh auth login` first: {auth_out}")

    title = body.title.strip() or conv.title or f"feat: {conv.worktree_branch}"
    await _exec(wt, "git", "add", "-A")
    await _exec(wt, "git", "commit", "-m", title)
    rc_push, push_out = await _exec(wt, "git", "push", "-u", "origin", conv.worktree_branch)
    if rc_push != 0:
        raise HTTPException(status_code=400, detail=f"git push failed: {push_out}")

    pr_cmd = [gh, "pr", "create", "--title", title, "--body", body.body.strip() or title]
    if body.base_branch.strip():
        pr_cmd.extend(["--base", body.base_branch.strip()])
    rc_pr, pr_out = await _exec(wt, *pr_cmd)
    if rc_pr != 0:
        raise HTTPException(status_code=400, detail=f"gh pr create failed: {pr_out}")
    return {"created": True, "branch": conv.worktree_branch, "pr_url": pr_out.splitlines()[-1].strip()}
