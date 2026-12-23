"""Approvals, Agent Fleet, and OpenTelemetry Observability Routers."""

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect, status

from aria.domain.model_registry import ModelLifecycle, RegisteredModel, RoutingPolicy
from aria.presentation.auth import verify_ws_token, ws_ticket_store
from aria.presentation.container import AppContainer
from aria.presentation.schemas import ApprovalDecisionRequest, QualifyModelRequest, ToggleModelRequest

router = APIRouter(prefix="/api", tags=["Control Plane Ops"])
ws_router = APIRouter(prefix="/api", tags=["WebSocket"])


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
    agents = [asdict(acp_caps)]
    if (native := getattr(c, "native_agent", None)) is not None:
        agents.append(asdict(await native.discover()))
    android_info = await c.verifier.android_status()
    studio_info = (
        await c.verifier.android_studio_status()
        if hasattr(c.verifier, "android_studio_status")
        else {"available": False}
    )
    mcp_servers = await c.mcp_registry.list_servers()
    privacy = c.settings.build_work_privacy_config()
    policy_val = (
        c.llm_router.get_routing_policy().value
        if hasattr(c.llm_router, "get_routing_policy")
        else c.settings.routing_policy
    )
    return {
        "acp_agents": agents,
        "llm_providers": c.llm_router.provider_status(),
        "routing_policy": policy_val,
        "mcp_servers": mcp_servers,
        "toolchains": {"android_cli": android_info, "android_studio": studio_info},
        "privacy": {
            "work_privacy_mode": privacy.enabled,
            "strict_local_only": privacy.strict_local_only,
            "allowed_providers": sorted(privacy.allowed_providers),
            "allowed_models": sorted(privacy.allowed_models),
            "protected_branches": sorted(privacy.protected_branches),
            "local_db_enforced": privacy.enabled,
        },
    }


def _serialize_model(m: RegisteredModel) -> dict[str, Any]:
    return {
        "id": m.id,
        "provider": m.provider,
        "gateway": m.gateway,
        "model_id": m.model_id,
        "display_name": m.display_name,
        "upstream_model": m.upstream_model,
        "access_type": m.access_type,
        "authentication": m.authentication,
        "trust_tier": m.trust_tier.value,
        "capabilities": list(m.capabilities),
        "context_window": m.context_window,
        "max_output_tokens": m.max_output_tokens,
        "quota": m.quota,
        "pricing": m.pricing,
        "status": m.status.value,
        "health_score": m.health_score,
        "benchmark_score": m.benchmark_score,
        "category_scores": m.category_scores,
        "priority": m.priority,
        "discovery_source": m.discovery_source,
        "last_verified": m.last_verified.isoformat() if m.last_verified else None,
        "consecutive_failures": m.consecutive_failures,
        "avg_latency_ms": m.avg_latency_ms,
        "cooldown_until": m.cooldown_until.isoformat() if m.cooldown_until else None,
    }


@router.get("/agents/fleet/models")
async def get_live_free_models(request: Request) -> dict[str, list[str]]:
    c = _container(request)
    return await c.llm_router.discover_live_free_models()


@router.get("/agents/fleet/hf-radar")
async def get_hf_trending_radar(request: Request) -> list[dict[str, Any]]:
    from aria.infrastructure.llm.hf_radar import fetch_hf_trending_radar

    c = _container(request)
    live = await c.llm_router.discover_live_free_models()
    available = [mid for mids in live.values() for mid in mids]
    return await fetch_hf_trending_radar(available)


@router.get("/agents/fleet/registry")
async def list_model_registry(
    request: Request,
    status: str | None = None,
    gateway: str | None = None,
) -> list[dict[str, Any]]:
    c = _container(request)
    lifecycle: ModelLifecycle | None = None
    if status:
        try:
            lifecycle = ModelLifecycle(status)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid model status: {status}") from exc
    models = await c.model_registry_repo.list_models(status=lifecycle, gateway=gateway)
    return [_serialize_model(m) for m in models]


@router.post("/agents/fleet/discover")
async def trigger_model_discovery(request: Request) -> dict[str, Any]:
    c = _container(request)
    return await c.model_discovery.discover_all()


@router.post("/agents/fleet/qualify-batch")
async def qualify_model_batch(request: Request) -> dict[str, Any]:
    c = _container(request)
    return await c.model_maintenance.run_once()


@router.post("/agents/fleet/routing-policy")
async def set_routing_policy(body: dict[str, str], request: Request) -> dict[str, str]:
    c = _container(request)
    raw = str(body.get("policy", "")).strip().lower()
    try:
        policy = RoutingPolicy(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid routing policy: {raw}") from exc
    return {"routing_policy": c.llm_router.set_routing_policy(policy).value}


@router.post("/agents/fleet/qualify")
async def qualify_registered_model(body: QualifyModelRequest, request: Request) -> dict[str, Any]:
    c = _container(request)
    try:
        return await c.model_qualifier.qualify_model(body.registry_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Model '{body.registry_id}' not found") from exc
    except (PermissionError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/agents/fleet/registry/toggle")
async def toggle_registered_model(body: ToggleModelRequest, request: Request) -> dict[str, Any]:
    c = _container(request)
    updated = await c.model_registry_repo.set_enabled(body.registry_id, body.enabled)
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Model '{body.registry_id}' not found")
    return _serialize_model(updated)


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


@ws_router.websocket("/ws/events")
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
