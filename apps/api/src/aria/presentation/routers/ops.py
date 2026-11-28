"""Approvals, Agent Fleet, and OpenTelemetry Observability Routers."""

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect, status

from aria.presentation.auth import verify_ws_token, ws_ticket_store
from aria.presentation.container import AppContainer
from aria.presentation.schemas import ApprovalDecisionRequest

router = APIRouter(prefix="/api", tags=["Control Plane Ops"])


def _container(req: Request) -> AppContainer:
    return req.app.state.container


@router.get("/approvals")
async def list_pending_approvals(request: Request, mission_id: str | None = None) -> list[dict[str, Any]]:
    c = _container(request)
    items = await c.approval_repo.list_pending(mission_id=mission_id)
    return [
        {
            "id": a.id,
            "mission_id": a.mission_id,
            "action_type": a.action_type,
            "title": a.title,
            "details": a.details,
            "risk_level": a.risk_level,
            "status": a.status.value,
            "created_at": a.created_at.isoformat(),
        }
        for a in items
    ]


@router.post("/approvals/{approval_id}/resolve")
async def resolve_approval(
    approval_id: str, body: ApprovalDecisionRequest, request: Request
) -> dict[str, Any]:
    c = _container(request)
    assert c.mission_service is not None
    res = await c.mission_service.resolve_approval(approval_id, body.approved, body.note)
    if res is None:
        raise HTTPException(status_code=404, detail="Approval request not found")
    return {"id": res.id, "status": res.status.value, "mission_id": res.mission_id}


@router.get("/agents/fleet")
async def get_agent_fleet(request: Request) -> dict[str, Any]:
    c = _container(request)
    acp_caps = await c.acp_gateway.discover()
    android_info = await c.verifier.android_status()
    mcp_servers = await c.mcp_registry.list_servers()
    return {
        "acp_agents": [asdict(acp_caps)],
        "llm_providers": c.llm_router.provider_status(),
        "mcp_servers": mcp_servers,
        "toolchains": {"android_cli": android_info},
    }


@router.get("/agents/fleet/models")
async def get_live_free_models(request: Request) -> dict[str, list[str]]:
    c = _container(request)
    return await c.llm_router.discover_live_free_models()


@router.get("/agents/mcp/{server_name}/tools")
async def get_mcp_server_tools(server_name: str, request: Request) -> list[dict[str, Any]]:
    c = _container(request)
    try:
        return await c.mcp_registry.list_server_tools(server_name)
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail=f"Failed to query MCP server '{server_name}': {exc}"
        ) from exc


@router.get("/observability/spans")
async def get_otel_spans(
    request: Request, mission_id: str | None = None, limit: int = 50
) -> list[dict[str, Any]]:
    c = _container(request)
    return await c.telemetry.list_spans(mission_id=mission_id, limit=limit)


@router.post("/auth/ws-ticket")
async def issue_ws_ticket() -> dict[str, Any]:
    return {"ticket": ws_ticket_store.issue(), "expires_in": 30}


@router.websocket("/ws/events")
async def websocket_events(websocket: WebSocket) -> None:
    if not await verify_ws_token(websocket):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    await websocket.accept()
    c: AppContainer = websocket.app.state.container
    c.event_bus.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        c.event_bus.disconnect(websocket)
    except Exception:
        c.event_bus.disconnect(websocket)
