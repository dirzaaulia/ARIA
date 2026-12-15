"""Workspace-scoped Multi-Conversation API Router."""

import asyncio
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from aria.domain.agent_tools import EnginePreference
from aria.domain.entities import Conversation, ExecutionMode
from aria.presentation.container import AppContainer
from aria.presentation.response_schemas import (
    ConversationMessageOut,
    ConversationOut,
    DiffOut,
    TurnOut,
)
from aria.presentation.schemas import (
    CreateConversationRequest,
    MergeWorktreeRequest,
    RenameConversationRequest,
    SendTurnRequest,
)

router = APIRouter(prefix="/api", tags=["Conversations"])


def _c(req: Request) -> AppContainer:
    return req.app.state.container


def _serialize_conv(conv: Conversation) -> dict[str, Any]:
    return {
        "id": conv.id,
        "workspace_id": conv.workspace_id,
        "title": conv.title,
        "worktree_path": conv.worktree_path,
        "worktree_branch": conv.worktree_branch,
        "created_at": conv.created_at.isoformat(),
        "updated_at": conv.updated_at.isoformat(),
    }


@router.get("/workspaces/{workspace_id}/conversations", response_model=list[ConversationOut])
async def list_workspace_conversations(workspace_id: str, request: Request) -> list[dict[str, Any]]:
    rows = await _c(request).conversation_repo.list_by_workspace(workspace_id)
    return [_serialize_conv(r) for r in rows]


@router.post("/workspaces/{workspace_id}/conversations", response_model=ConversationOut)
async def create_workspace_conversation(
    workspace_id: str, body: CreateConversationRequest, request: Request
) -> dict[str, Any]:
    c = _c(request)
    ws = await c.workspace_repo.get(workspace_id)
    if ws is None:
        raise HTTPException(status_code=404, detail=f"Workspace '{workspace_id}' not found")
    assert c.conversation_service is not None
    conv = await c.conversation_service.create_conversation(workspace_id, Path(ws["path"]), body.title)
    return _serialize_conv(conv)


@router.patch("/conversations/{conversation_id}")
async def rename_conversation(
    conversation_id: str, body: RenameConversationRequest, request: Request
) -> dict[str, Any]:
    c = _c(request)
    conv = await c.conversation_repo.get_conversation(conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    conv.title = body.title.strip()
    await c.conversation_repo.update_conversation(conv)
    return _serialize_conv(conv)


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(conversation_id: str, request: Request) -> dict[str, Any]:
    c = _c(request)
    conv = await c.conversation_repo.get_conversation(conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    ws = await c.workspace_repo.get(conv.workspace_id)
    assert c.conversation_service is not None
    root = Path(ws["path"]) if ws else Path.cwd()
    await c.conversation_service.delete_conversation(conv, root)
    return {"deleted": True, "id": conversation_id}


@router.get("/conversations/{conversation_id}/messages", response_model=list[ConversationMessageOut])
async def list_conversation_messages(conversation_id: str, request: Request) -> list[dict[str, Any]]:
    c = _c(request)
    msgs = await c.conversation_repo.list_messages(conversation_id)
    return [
        {
            "seq": m.seq,
            "conversation_id": m.conversation_id,
            "mission_id": m.mission_id,
            "role": m.role,
            "content": m.content,
            "metadata": m.metadata,
            "created_at": m.created_at.isoformat(),
        }
        for m in msgs
    ]


@router.post("/conversations/{conversation_id}/turns", response_model=TurnOut)
async def send_conversation_turn(
    conversation_id: str, body: SendTurnRequest, request: Request
) -> dict[str, Any]:
    c = _c(request)
    conv = await c.conversation_repo.get_conversation(conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    ws = await c.workspace_repo.get(conv.workspace_id)
    if ws is None:
        raise HTTPException(status_code=404, detail="Parent workspace not found")
    assert c.conversation_service is not None
    mission = await c.conversation_service.send_turn(
        conv,
        Path(ws["path"]),
        body.prompt,
        ExecutionMode(body.mode),
        engine=EnginePreference(body.engine),
    )
    return {
        "mission_id": mission.id,
        "conversation_id": conv.id,
        "conversation_title": conv.title,
        "mode": mission.mode.value,
        "engine": body.engine,
        "worktree_path": mission.worktree_path,
        "worktree_branch": mission.worktree_branch,
    }


@router.post("/conversations/{conversation_id}/compact")
async def compact_conversation_history(conversation_id: str, request: Request) -> dict[str, Any]:
    c = _c(request)
    conv = await c.conversation_repo.get_conversation(conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    assert c.conversation_service is not None
    return await c.conversation_service.compact_conversation(conv)


@router.get("/conversations/{conversation_id}/diffs", response_model=DiffOut)
async def get_conversation_diffs(
    conversation_id: str, request: Request, file_path: str | None = None
) -> dict[str, Any]:
    c = _c(request)
    conv = await c.conversation_repo.get_conversation(conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    wt = Path(conv.worktree_path) if conv.worktree_path else None
    if wt is None or not wt.exists():
        return {"files": [], "active_diff": None}
    changed = await asyncio.to_thread(c.worktrees.list_changed_files, wt)
    target = file_path or (changed[0].path if changed else None)
    pair = None
    if target:
        try:
            dp = await asyncio.to_thread(c.worktrees.get_diff_pair, wt, target)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        pair = {"file_path": dp.file_path, "original": dp.original, "modified": dp.modified}
    return {"files": [{"path": f.path, "status": f.status} for f in changed], "active_diff": pair}


@router.post("/conversations/{conversation_id}/merge")
async def merge_conversation_worktree(
    conversation_id: str, body: MergeWorktreeRequest, request: Request
) -> dict[str, Any]:
    c = _c(request)
    conv = await c.conversation_repo.get_conversation(conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    ws = await c.workspace_repo.get(conv.workspace_id)
    if ws is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    assert c.conversation_service is not None
    sess = c.conversation_service.get_worktree_session(conv, Path(ws["path"]))
    res = await asyncio.to_thread(c.worktrees.merge_worktree, sess, body.commit_message)
    if res.get("merged"):
        conv.worktree_path = None
        conv.worktree_branch = None
        await c.conversation_repo.update_conversation(conv)
    return res


@router.post("/conversations/{conversation_id}/discard")
async def discard_conversation_worktree(conversation_id: str, request: Request) -> dict[str, Any]:
    c = _c(request)
    conv = await c.conversation_repo.get_conversation(conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    ws = await c.workspace_repo.get(conv.workspace_id)
    if ws is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    assert c.conversation_service is not None
    sess = c.conversation_service.get_worktree_session(conv, Path(ws["path"]))
    await asyncio.to_thread(c.worktrees.discard_worktree, sess)
    conv.worktree_path = None
    conv.worktree_branch = None
    await c.conversation_repo.update_conversation(conv)
    return {"discarded": True, "conversation_id": conversation_id}


_ARTIFACT_NAME_RE = re.compile(r"^[a-zA-Z0-9._-]+\.(?:png|jpg|jpeg|webp)$")


@router.get("/conversations/{conversation_id}/artifacts/{filename}")
async def get_conversation_artifact(conversation_id: str, filename: str, request: Request) -> FileResponse:
    if not _ARTIFACT_NAME_RE.match(filename):
        raise HTTPException(status_code=400, detail="Invalid artifact filename")
    c = _c(request)
    conv = await c.conversation_repo.get_conversation(conversation_id)
    if conv is None or not conv.worktree_path:
        raise HTTPException(status_code=404, detail="Conversation worktree not found")
    art_dir = (Path(conv.worktree_path) / ".aria-artifacts").resolve()
    target = (art_dir / filename).resolve()
    if not target.is_relative_to(art_dir):
        raise HTTPException(status_code=403, detail="Artifact path traversal forbidden")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Artifact not found")
    return FileResponse(target)
