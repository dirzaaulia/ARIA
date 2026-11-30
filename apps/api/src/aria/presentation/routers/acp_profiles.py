"""Antigravity Policy-Safe Single-Active Profile Pool API Router."""

from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from aria.domain.acp_profiles import ACPProfile, ACPProfileTier, compute_quota_health
from aria.presentation.container import AppContainer

router = APIRouter(prefix="/api/agents/fleet/acp-profiles", tags=["ACP Profile Pool"])


class ACPProfileUpsertRequest(BaseModel):
    id: str = Field(..., min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")
    label: str = Field(..., min_length=1, max_length=120)
    tier: Literal["pro", "plus", "standard"] = "pro"
    app_data_dir: str = Field(..., min_length=1, max_length=120, pattern=r"^[a-zA-Z0-9._-]+$")
    priority: int | None = None
    enabled: bool | None = None


class ACPProfilePatchRequest(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=120)
    tier: Literal["pro", "plus", "standard"] | None = None
    enabled: bool | None = None
    priority: int | None = None


def _c(req: Request) -> AppContainer:
    return req.app.state.container


def _serialize_profile(p: ACPProfile) -> dict[str, Any]:
    qh = compute_quota_health(p, datetime.now(UTC))
    return {
        "id": p.id,
        "label": p.label,
        "tier": p.tier.value,
        "app_data_dir": p.app_data_dir,
        "priority": p.priority,
        "enabled": p.enabled,
        "status": p.status.value,
        "requests_count": p.requests_count,
        "consecutive_failures": p.consecutive_failures,
        "cooldown_until": p.cooldown_until.isoformat() if p.cooldown_until else None,
        "last_used_at": p.last_used_at.isoformat() if p.last_used_at else None,
        "last_error": p.last_error,
        "login_command": f"agy acp --app-data-dir={p.app_data_dir} --login",
        "quota_health": qh.health.value,
        "soft_quota_limit": qh.soft_limit,
        "usage_ratio": qh.usage_ratio,
        "quota_warning": qh.warning,
    }


@router.get("")
async def list_acp_profiles(request: Request) -> list[dict[str, Any]]:
    profiles = await _c(request).acp_profile_repo.list_profiles()
    return [_serialize_profile(p) for p in profiles]


@router.post("")
async def upsert_acp_profile(body: ACPProfileUpsertRequest, request: Request) -> dict[str, Any]:
    c = _c(request)
    repo = c.acp_profile_repo
    pid = body.id.strip()
    existing = await repo.list_profiles()
    enabled = not any(p.enabled and p.id != pid for p in existing) if body.enabled is None else body.enabled
    tier = ACPProfileTier(body.tier)
    default_prio = 80 if tier == ACPProfileTier.PRO else (50 if tier == ACPProfileTier.PLUS else 30)
    profile = ACPProfile(
        id=pid,
        label=body.label.strip(),
        tier=tier,
        app_data_dir=body.app_data_dir.strip(),
        priority=body.priority if body.priority is not None else default_prio,
        enabled=enabled,
    )
    saved = await repo.upsert_profile(profile)
    if saved.enabled:
        activated = await repo.activate_profile(saved.id)
        if activated is not None:
            saved = activated
        await c.acp_gateway.close_warm_sessions()
    return _serialize_profile(saved)


@router.post("/{profile_id}/activate")
async def activate_acp_profile(profile_id: str, request: Request) -> dict[str, Any]:
    c = _c(request)
    activated = await c.acp_profile_repo.activate_profile(profile_id)
    if activated is None:
        raise HTTPException(status_code=404, detail=f"ACP profile '{profile_id}' not found")
    await c.acp_gateway.close_warm_sessions()
    return _serialize_profile(activated)


@router.patch("/{profile_id}")
async def patch_acp_profile(
    profile_id: str, body: ACPProfilePatchRequest, request: Request
) -> dict[str, Any]:
    c = _c(request)
    repo = c.acp_profile_repo
    existing = await repo.get_profile(profile_id)
    if existing is None:
        raise HTTPException(status_code=404, detail=f"ACP profile '{profile_id}' not found")
    if body.label is not None:
        existing.label = body.label.strip()
    if body.tier is not None:
        existing.tier = ACPProfileTier(body.tier)
    if body.priority is not None:
        existing.priority = body.priority
    if body.enabled is False:
        existing.enabled = False
    saved = await repo.upsert_profile(existing)
    if body.enabled is True:
        activated = await repo.activate_profile(profile_id)
        if activated is not None:
            saved = activated
        await c.acp_gateway.close_warm_sessions()
    elif body.enabled is False:
        await c.acp_gateway.close_warm_sessions()
    return _serialize_profile(saved)


@router.post("/{profile_id}/reset")
async def reset_acp_profile_health(profile_id: str, request: Request) -> dict[str, Any]:
    updated = await _c(request).acp_profile_repo.reset_health(profile_id)
    if updated is None:
        raise HTTPException(status_code=404, detail=f"ACP profile '{profile_id}' not found")
    return _serialize_profile(updated)


@router.delete("/{profile_id}")
async def delete_acp_profile(profile_id: str, request: Request) -> dict[str, Any]:
    c = _c(request)
    deleted = await c.acp_profile_repo.delete_profile(profile_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"ACP profile '{profile_id}' not found")
    await c.acp_gateway.close_warm_sessions()
    return {"deleted": True, "id": profile_id}
