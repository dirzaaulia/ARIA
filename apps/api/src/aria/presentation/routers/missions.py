"""Mission Control API Router: dispatch, history, replay, worktree merge/discard."""

import asyncio
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from aria.domain.entities import ExecutionMode
from aria.presentation.container import AppContainer
from aria.presentation.response_schemas import (
    DiffOut,
    DispatchOut,
    MissionEventOut,
    MissionOut,
)
from aria.presentation.schemas import DispatchMissionRequest, MergeWorktreeRequest

router = APIRouter(prefix="/api/missions", tags=["Missions"])


def _container(req: Request) -> AppContainer:
    return req.app.state.container


@router.get("", response_model=list[MissionOut])
async def list_missions(request: Request, limit: int = 30) -> list[dict[str, Any]]:
    c = _container(request)
    missions = await c.mission_repo.list_missions(limit=limit)
    return [
        {
            "id": m.id,
            "workspace_id": m.workspace_id,
            "conversation_id": m.conversation_id,
            "objective": m.objective,
            "mode": m.mode.value,
            "status": m.status.value,
            "plan_steps": m.plan_steps,
            "active_roles": [r.value for r in m.active_roles],
            "worktree_path": m.worktree_path,
            "worktree_branch": m.worktree_branch,
            "final_output": m.final_output,
            "error": m.error,
            "created_at": m.created_at.isoformat(),
            "updated_at": m.updated_at.isoformat(),
        }
        for m in missions
    ]


@router.post("", response_model=DispatchOut)
async def dispatch_mission(body: DispatchMissionRequest, request: Request) -> dict[str, Any]:
    c = _container(request)
    ws = await c.workspace_repo.get(body.workspace_id)
    if ws is None:
        raise HTTPException(status_code=404, detail=f"Workspace '{body.workspace_id}' not found")
    ws_path = Path(ws["path"])
    if not ws_path.exists():
        raise HTTPException(status_code=400, detail=f"Workspace path does not exist: {ws_path}")
    assert c.mission_service is not None
    m = await c.mission_service.dispatch_mission(
        workspace_id=body.workspace_id,
        workspace_path=ws_path,
        objective=body.objective,
        requested_mode=ExecutionMode(body.mode),
        engine=body.engine,
    )
    return {
        "id": m.id,
        "status": m.status.value,
        "mode": m.mode.value,
        "worktree_path": m.worktree_path,
        "worktree_branch": m.worktree_branch,
    }


@router.get("/{mission_id}/events", response_model=list[MissionEventOut])
async def get_mission_events(mission_id: str, request: Request) -> list[dict[str, Any]]:
    c = _container(request)
    events = await c.mission_repo.list_events(mission_id)
    return [
        {
            "mission_id": e.mission_id,
            "kind": e.kind.value,
            "agent_role": e.agent_role,
            "payload": e.payload,
            "timestamp": e.timestamp.isoformat(),
        }
        for e in events
    ]


@router.get("/{mission_id}/diffs", response_model=DiffOut)
async def get_mission_diffs(
    mission_id: str, request: Request, file_path: str | None = None
) -> dict[str, Any]:
    c = _container(request)
    m = await c.mission_repo.get_mission(mission_id)
    if m is None or not m.worktree_path:
        raise HTTPException(status_code=404, detail="Mission worktree not found")
    wt = Path(m.worktree_path)
    changed = await asyncio.to_thread(c.worktrees.list_changed_files, wt)
    pair = None
    target = file_path or (changed[0].path if changed else None)
    if target:
        try:
            dp = await asyncio.to_thread(c.worktrees.get_diff_pair, wt, target)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        pair = {"file_path": dp.file_path, "original": dp.original, "modified": dp.modified}
    return {"files": [{"path": f.path, "status": f.status} for f in changed], "active_diff": pair}


@router.post("/{mission_id}/merge")
async def merge_mission_worktree(
    mission_id: str, body: MergeWorktreeRequest, request: Request
) -> dict[str, Any]:
    c = _container(request)
    m = await c.mission_repo.get_mission(mission_id)
    if m is None:
        raise HTTPException(status_code=404, detail="Mission not found")
    ws = await c.workspace_repo.get(m.workspace_id)
    if ws is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    assert c.mission_service is not None
    sess = c.mission_service.build_worktree_session(m, Path(ws["path"]))
    return await asyncio.to_thread(c.worktrees.merge_worktree, sess, body.commit_message)


@router.post("/{mission_id}/discard")
async def discard_mission_worktree(mission_id: str, request: Request) -> dict[str, Any]:
    c = _container(request)
    m = await c.mission_repo.get_mission(mission_id)
    if m is None:
        raise HTTPException(status_code=404, detail="Mission not found")
    ws = await c.workspace_repo.get(m.workspace_id)
    if ws is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    assert c.mission_service is not None
    sess = c.mission_service.build_worktree_session(m, Path(ws["path"]))
    await asyncio.to_thread(c.worktrees.discard_worktree, sess)
    return {"discarded": True, "mission_id": mission_id}


@router.post("/{mission_id}/cancel")
async def cancel_mission(mission_id: str, request: Request) -> dict[str, Any]:
    c = _container(request)
    assert c.mission_service is not None
    m = await c.mission_service.cancel_mission(mission_id)
    if m is None:
        raise HTTPException(status_code=404, detail="Mission not found")
    return {"id": m.id, "status": m.status.value}
