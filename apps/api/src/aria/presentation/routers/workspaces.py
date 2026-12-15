"""Workspaces, Host Folder Browser, File Explorer, Diff Center, and Hybrid Memory Router."""

import asyncio
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from aria.infrastructure.git import native_picker, workspace_fs
from aria.infrastructure.git.workspace_guard import validate_host_path
from aria.presentation.container import AppContainer
from aria.presentation.response_schemas import (
    DiffOut,
    FileTreeNodeOut,
    MemoryHitOut,
    WorkspaceOut,
)
from aria.presentation.routers.github_repos import resolve_github_token
from aria.presentation.schemas import (
    CloneWorkspaceRequest,
    FileCreateRequest,
    FileRenameRequest,
    FileWriteRequest,
    RegisterWorkspaceRequest,
    SaveMemoryRequest,
)

router = APIRouter(prefix="/api/workspaces", tags=["Workspaces"])


def _container(req: Request) -> AppContainer:
    return req.app.state.container


def _slugify_ws_id(raw: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", raw.lower()).strip("-") or "workspace"


async def _resolve_base_path(c: AppContainer, workspace_id: str, conversation_id: str | None) -> Path:
    if conversation_id:
        conv = await c.conversation_repo.get_conversation(conversation_id)
        if conv and conv.worktree_path and Path(conv.worktree_path).exists():
            return Path(conv.worktree_path)
    ws = await c.workspace_repo.get(workspace_id)
    if ws is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return Path(ws["path"])


@router.get("", response_model=list[WorkspaceOut])
async def list_workspaces(request: Request) -> list[dict[str, Any]]:
    c = _container(request)
    rows = await c.workspace_repo.list_all()
    for r in rows:
        p = Path(r["path"])
        r["exists"] = p.exists()
        r["stack"] = c.verifier.detect_stack(p) if p.exists() else r.get("stack", "unknown")
    return rows


@router.get("/browse")
async def browse_host_folders(request: Request, path: str | None = None) -> dict[str, Any]:
    roots = _container(request).settings.parse_allowed_workspace_roots()
    try:
        return await asyncio.to_thread(workspace_fs.browse_directories, path, roots)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.post("/pick-folder")
async def pick_native_host_folder() -> dict[str, Any]:
    return await asyncio.to_thread(native_picker.pick_native_folder)


@router.post("", response_model=WorkspaceOut)
async def register_workspace(body: RegisterWorkspaceRequest, request: Request) -> dict[str, Any]:
    c = _container(request)
    try:
        p = validate_host_path(Path(body.path), c.settings.parse_allowed_workspace_roots())
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if not p.exists():
        raise HTTPException(status_code=400, detail=f"Path does not exist: {p}")
    ws_id = _slugify_ws_id(body.id or body.name)
    stack = c.verifier.detect_stack(p)
    return await c.workspace_repo.upsert(ws_id, body.name, str(p), body.default_branch, stack)


@router.post("/clone", response_model=WorkspaceOut)
async def clone_workspace(body: CloneWorkspaceRequest, request: Request) -> dict[str, Any]:
    c = _container(request)
    token = body.token
    username = body.username
    if (
        not token
        and body.repo_url.strip().lower().startswith("https://github.com/")
        and (gh_tok := resolve_github_token(c))
    ):
        token = gh_tok
        username = username or "x-access-token"
    try:
        dest = await workspace_fs.clone_git_repository(
            body.repo_url,
            Path(body.target_parent),
            body.folder_name,
            username,
            token,
            allowed_roots=c.settings.parse_allowed_workspace_roots(),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    ws_id = _slugify_ws_id(dest.name)
    stack = c.verifier.detect_stack(dest)
    return await c.workspace_repo.upsert(ws_id, dest.name, str(dest), "main", stack)


@router.delete("/{workspace_id}")
async def delete_workspace(workspace_id: str, request: Request) -> dict[str, Any]:
    c = _container(request)
    ok = await c.workspace_repo.delete(workspace_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return {"deleted": True}


@router.get("/{workspace_id}/tree", response_model=list[FileTreeNodeOut])
async def get_workspace_tree(
    workspace_id: str,
    request: Request,
    subpath: str = "",
    q: str = "",
    limit: int = 250,
    conversation_id: str | None = None,
) -> list[dict[str, Any]]:
    base_path = await _resolve_base_path(_container(request), workspace_id, conversation_id)
    try:
        return await asyncio.to_thread(
            workspace_fs.list_workspace_tree, base_path, query=q, subpath=subpath, limit=limit
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.post("/{workspace_id}/fs/create")
async def create_workspace_fs_entry(
    workspace_id: str, body: FileCreateRequest, request: Request, conversation_id: str | None = None
) -> dict[str, Any]:
    base_path = await _resolve_base_path(_container(request), workspace_id, conversation_id)
    try:
        return workspace_fs.create_workspace_entry(base_path, body.path, body.is_dir)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/{workspace_id}/fs/rename")
async def rename_workspace_fs_entry(
    workspace_id: str, body: FileRenameRequest, request: Request, conversation_id: str | None = None
) -> dict[str, Any]:
    base_path = await _resolve_base_path(_container(request), workspace_id, conversation_id)
    try:
        return workspace_fs.rename_workspace_entry(base_path, body.old_path, body.new_path)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except (FileNotFoundError, FileExistsError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{workspace_id}/file")
async def read_workspace_file(
    workspace_id: str, file_path: str, request: Request, conversation_id: str | None = None
) -> dict[str, Any]:
    base_path = await _resolve_base_path(_container(request), workspace_id, conversation_id)
    try:
        content = await asyncio.to_thread(workspace_fs.read_workspace_file, base_path, file_path)
        return {"file_path": file_path, "content": content}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc


@router.post("/{workspace_id}/file")
async def write_workspace_file(
    workspace_id: str, body: FileWriteRequest, request: Request, conversation_id: str | None = None
) -> dict[str, Any]:
    base_path = await _resolve_base_path(_container(request), workspace_id, conversation_id)
    try:
        await asyncio.to_thread(workspace_fs.write_workspace_file, base_path, body.file_path, body.content)
        return {"saved": True, "file_path": body.file_path}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.get("/{workspace_id}/diffs", response_model=DiffOut)
async def get_workspace_diffs(
    workspace_id: str, request: Request, file_path: str | None = None
) -> dict[str, Any]:
    c = _container(request)
    ws = await c.workspace_repo.get(workspace_id)
    if ws is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    root = Path(ws["path"])
    changed = await asyncio.to_thread(c.worktrees.list_changed_files, root)
    target = file_path or (changed[0].path if changed else None)
    pair = None
    if target:
        try:
            dp = await asyncio.to_thread(c.worktrees.get_diff_pair, root, target)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        pair = {"file_path": dp.file_path, "original": dp.original, "modified": dp.modified}
    return {"files": [{"path": f.path, "status": f.status} for f in changed], "active_diff": pair}


@router.post("/memory")
async def save_memory(body: SaveMemoryRequest, request: Request) -> dict[str, Any]:
    c = _container(request)
    entry = await c.memory_repo.save_finding(body.workspace_id, body.title, body.content, tuple(body.tags))
    return {"id": entry.id, "title": entry.title, "verified": entry.verified}


@router.get("/{workspace_id}/memory", response_model=list[MemoryHitOut])
async def search_memory(workspace_id: str, q: str, request: Request, limit: int = 5) -> list[dict[str, Any]]:
    c = _container(request)
    items = await c.memory_repo.hybrid_search(workspace_id, q, limit=limit)
    return [
        {"id": m.id, "title": m.title, "content": m.content, "tags": list(m.tags), "score": m.score}
        for m in items
    ]
