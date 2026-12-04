"""CRUD and manual trigger routes for recurring scheduled missions (`/api/schedules`)."""

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from aria.presentation.container import AppContainer

router = APIRouter(prefix="/api/schedules", tags=["Scheduled Automations"])


class CreateScheduleRequest(BaseModel):
    name: str
    workspace_id: str
    prompt: str
    cron_expr: str
    mode: str = "mission"
    engine: str = "auto"


def _serialize(s: Any) -> dict[str, Any]:
    return {
        "id": s.id,
        "name": s.name,
        "workspace_id": s.workspace_id,
        "prompt": s.prompt,
        "cron_expr": s.cron_expr,
        "mode": s.mode,
        "engine": s.engine,
        "enabled": s.enabled,
        "last_status": s.last_status,
        "last_run_at": s.last_run_at.isoformat() if s.last_run_at else None,
        "next_run_at": s.next_run_at.isoformat() if s.next_run_at else None,
    }


@router.get("")
async def list_schedules(request: Request) -> list[dict[str, Any]]:
    c: AppContainer = request.app.state.container
    assert c.schedule_repo is not None
    return [_serialize(s) for s in await c.schedule_repo.list_all()]


@router.post("")
async def create_schedule(body: CreateScheduleRequest, request: Request) -> dict[str, Any]:
    c: AppContainer = request.app.state.container
    assert c.schedule_repo is not None
    try:
        item = await c.schedule_repo.create(
            body.name, body.workspace_id, body.prompt, body.cron_expr, body.mode, body.engine
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _serialize(item)


@router.post("/{schedule_id}/toggle")
async def toggle_schedule(schedule_id: str, request: Request) -> dict[str, Any]:
    c: AppContainer = request.app.state.container
    assert c.schedule_repo is not None
    item = await c.schedule_repo.toggle(schedule_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Schedule not found")
    return _serialize(item)


@router.post("/{schedule_id}/run-now")
async def run_schedule_now(schedule_id: str, request: Request) -> dict[str, Any]:
    c: AppContainer = request.app.state.container
    assert c.scheduler_service is not None
    try:
        mission_id = await c.scheduler_service.trigger_once(schedule_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"triggered": True, "mission_id": mission_id}


@router.delete("/{schedule_id}")
async def delete_schedule(schedule_id: str, request: Request) -> dict[str, bool]:
    c: AppContainer = request.app.state.container
    assert c.schedule_repo is not None
    if not await c.schedule_repo.delete(schedule_id):
        raise HTTPException(status_code=404, detail="Schedule not found")
    return {"deleted": True}
