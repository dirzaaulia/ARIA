"""Workspaces, Host Folder Browser, File Explorer, Diff Center, and Hybrid Memory Router."""

from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from aria.infrastructure.git import workspace_fs
from aria.presentation.container import AppContainer
from aria.presentation.schemas import (
    CloneWorkspaceRequest,
    FileWriteRequest,
    RegisterWorkspaceRequest,
    SaveMemoryRequest,
)

router = APIRouter(prefix="/api/workspaces", tags=["Workspaces"])


def _container(req: Request) -> AppContainer:
    return req.app.state.container


@router.get("")
async def list_workspaces(request: Request) -> list[dict[str, Any]]:
    c = _container(request)
    rows = await c.workspace_repo.list_all()
    for r in rows:
        p = Path(r["path"])
        r["exists"] = p.exists()
        r["stack"] = c.verifier.detect_stack(p) if p.exists() else r.get("stack", "unknown")
    return rows


@router.get("/browse")
async def browse_host_folders(path: str | None = None) -> dict[str, Any]:
    return workspace_fs.browse_directories(path)


@router.post("")
async def register_workspace(body: RegisterWorkspaceRequest, request: Request) -> dict[str, Any]:
    c = _container(request)
    p = Path(body.path).expanduser().resolve()
    if not p.exists():
        raise HTTPException(status_code=400, detail=f"Path does not exist: {p}")
    ws_id = body.id or body.name.lower().replace(" ", "-")
    stack = c.verifier.detect_stack(p)
    return await c.workspace_repo.upsert(ws_id, body.name, str(p), body.default_branch, stack)


@router.post("/clone")
async def clone_workspace(body: CloneWorkspaceRequest, request: Request) -> dict[str, Any]:
    c = _container(request)
    try:
        dest = await workspace_fs.clone_git_repository(
            body.repo_url,
            Path(body.target_parent),
            body.folder_name,
            body.username,
            body.token,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    ws_id = dest.name.lower().replace(" ", "-")
    stack = c.verifier.detect_stack(dest)
    return await c.workspace_repo.upsert(ws_id, dest.name, str(dest), "main", stack)


@router.delete("/{workspace_id}")
async def delete_workspace(workspace_id: str, request: Request) -> dict[str, Any]:
    c = _container(request)
    ok = await c.workspace_repo.delete(workspace_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return {"deleted": True}


@router.get("/{workspace_id}/tree")
async def get_workspace_tree(
    workspace_id: str, request: Request, q: str = "", limit: int = 350
) -> list[dict[str, Any]]:
    c = _container(request)
    ws = await c.workspace_repo.get(workspace_id)
    if ws is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return workspace_fs.list_workspace_tree(Path(ws["path"]), query=q, limit=limit)


@router.get("/{workspace_id}/file")
async def read_workspace_file(
    workspace_id: str, file_path: str, request: Request, conversation_id: str | None = None
) -> dict[str, Any]:
    c = _container(request)
    base_path: Path | None = None
    if conversation_id:
        conv = await c.conversation_repo.get_conversation(conversation_id)
        if conv and conv.worktree_path and Path(conv.worktree_path).exists():
            base_path = Path(conv.worktree_path)
    if base_path is None:
        ws = await c.workspace_repo.get(workspace_id)
        if ws is None:
            raise HTTPException(status_code=404, detail="Workspace not found")
        base_path = Path(ws["path"])
    try:
        content = workspace_fs.read_workspace_file(base_path, file_path)
        return {"file_path": file_path, "content": content}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{workspace_id}/file")
async def write_workspace_file(
    workspace_id: str, body: FileWriteRequest, request: Request, conversation_id: str | None = None
) -> dict[str, Any]:
    c = _container(request)
    base_path: Path | None = None
    if conversation_id:
        conv = await c.conversation_repo.get_conversation(conversation_id)
        if conv and conv.worktree_path and Path(conv.worktree_path).exists():
            base_path = Path(conv.worktree_path)
    if base_path is None:
        ws = await c.workspace_repo.get(workspace_id)
        if ws is None:
            raise HTTPException(status_code=404, detail="Workspace not found")
        base_path = Path(ws["path"])
    try:
        workspace_fs.write_workspace_file(base_path, body.file_path, body.content)
        return {"saved": True, "file_path": body.file_path}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.get("/{workspace_id}/diffs")
async def get_workspace_diffs(
    workspace_id: str, request: Request, file_path: str | None = None
) -> dict[str, Any]:
    c = _container(request)
    ws = await c.workspace_repo.get(workspace_id)
    if ws is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    root = Path(ws["path"])
    changed = c.worktrees.list_changed_files(root)
    target = file_path or (changed[0].path if changed else None)
    pair = None
    if target:
        dp = c.worktrees.get_diff_pair(root, target)
        pair = {"file_path": dp.file_path, "original": dp.original, "modified": dp.modified}
    return {"files": [{"path": f.path, "status": f.status} for f in changed], "active_diff": pair}


@router.post("/memory")
async def save_memory(body: SaveMemoryRequest, request: Request) -> dict[str, Any]:
    c = _container(request)
    entry = await c.memory_repo.save_finding(body.workspace_id, body.title, body.content, tuple(body.tags))
    return {"id": entry.id, "title": entry.title, "verified": entry.verified}


@router.get("/{workspace_id}/memory")
async def search_memory(workspace_id: str, q: str, request: Request, limit: int = 5) -> list[dict[str, Any]]:
    c = _container(request)
    items = await c.memory_repo.hybrid_search(workspace_id, q, limit=limit)
    return [
        {"id": m.id, "title": m.title, "content": m.content, "tags": list(m.tags), "score": m.score}
        for m in items
    ]
