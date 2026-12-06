"""Unit tests for Policy-Safe Single-Active Antigravity Account Mode, Quota Health & Manual Switch."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aria.domain.acp_profiles import (
    ACPProfile,
    ACPProfileStatus,
    ACPProfileTier,
    QuotaHealth,
    classify_acp_error,
    compute_quota_health,
    pick_primary_active_profile,
    select_active_acp_profile,
)
from aria.domain.entities import AgentRole, AgentTaskResult
from aria.domain.events import DomainEvent
from aria.infrastructure.acp import antigravity_adapter as acp_mod
from aria.infrastructure.acp.antigravity_adapter import AntigravityACPAdapter
from aria.infrastructure.config.settings import Settings
from aria.presentation.routers import acp_profiles as acp_router


class FakeACPProfileRepo:
    def __init__(self, profiles: list[ACPProfile]) -> None:
        self.items: dict[str, ACPProfile] = {p.id: p for p in profiles}

    async def list_profiles(self) -> list[ACPProfile]:
        return list(self.items.values())

    async def get_profile(self, profile_id: str) -> ACPProfile | None:
        return self.items.get(profile_id)

    async def upsert_profile(self, profile: ACPProfile) -> ACPProfile:
        self.items[profile.id] = profile
        return profile

    async def delete_profile(self, profile_id: str) -> bool:
        return self.items.pop(profile_id, None) is not None

    async def activate_profile(self, profile_id: str) -> ACPProfile | None:
        target = self.items.get(profile_id)
        if target is None:
            return None
        for p in self.items.values():
            p.enabled = p.id == profile_id
        if target.status == ACPProfileStatus.DISABLED:
            target.status = ACPProfileStatus.ACTIVE
        return target

    async def enforce_single_active(self) -> str | None:
        enabled = [p for p in self.items.values() if p.enabled]
        if len(enabled) <= 1:
            return enabled[0].id if enabled else None
        winner = pick_primary_active_profile(enabled)
        wid = winner.id if winner else enabled[0].id
        for p in enabled:
            p.enabled = p.id == wid
        return wid

    async def record_usage(self, profile_id: str) -> None:
        if p := self.items.get(profile_id):
            p.requests_count += 1
            p.consecutive_failures = 0
            p.status = ACPProfileStatus.ACTIVE
            p.cooldown_until = None
            p.last_used_at = datetime.now(UTC)

    async def record_failure(
        self, profile_id: str, status: ACPProfileStatus, cooldown_seconds: float, error: str
    ) -> None:
        if p := self.items.get(profile_id):
            p.consecutive_failures += 1
            p.status = status
            p.cooldown_until = (
                datetime.now(UTC) + timedelta(seconds=cooldown_seconds) if cooldown_seconds > 0 else None
            )
            p.last_error = error
            p.last_used_at = datetime.now(UTC)

    async def reset_health(self, profile_id: str) -> ACPProfile | None:
        if p := self.items.get(profile_id):
            p.status = ACPProfileStatus.ACTIVE
            p.requests_count = 0
            p.cooldown_until = None
            p.consecutive_failures = 0
            p.last_error = None
        return self.items.get(profile_id)


def test_single_active_profile_never_auto_rotates_to_standby() -> None:
    t0 = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)
    pro1 = ACPProfile("pro-1", "Pro 1", ACPProfileTier.PRO, "dir-p1", enabled=True)
    pro2 = ACPProfile("pro-2", "Pro 2", ACPProfileTier.PRO, "dir-p2", enabled=False)
    plus1 = ACPProfile("plus-1", "Plus 1", ACPProfileTier.PLUS, "dir-pl1", enabled=False)
    profiles = [plus1, pro2, pro1]

    selected = select_active_acp_profile(profiles, t0)
    assert selected is not None and selected.id == "pro-1"

    pro1.status = ACPProfileStatus.COOLDOWN
    pro1.cooldown_until = t0 + timedelta(minutes=15)
    assert select_active_acp_profile(profiles, t0 + timedelta(minutes=1)) is None

    assert select_active_acp_profile(profiles, t0 + timedelta(minutes=20)) is not None


def test_compute_quota_health_states() -> None:
    now = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)
    healthy = ACPProfile("p1", "P1", ACPProfileTier.PRO, "d1", requests_count=5)
    assert compute_quota_health(healthy, now).health == QuotaHealth.HEALTHY

    high_count = ACPProfile("p2", "P2", ACPProfileTier.PRO, "d2", requests_count=30)
    assert compute_quota_health(high_count, now).health == QuotaHealth.HEALTHY

    low_fail = ACPProfile("p3", "P3", ACPProfileTier.PRO, "d3", consecutive_failures=1)
    assert compute_quota_health(low_fail, now).health == QuotaHealth.LOW

    exhausted = ACPProfile(
        "p4",
        "P4",
        ACPProfileTier.PRO,
        "d4",
        status=ACPProfileStatus.COOLDOWN,
        cooldown_until=now + timedelta(minutes=10),
    )
    assert compute_quota_health(exhausted, now).health == QuotaHealth.EXHAUSTED

    auth_req = ACPProfile("p5", "P5", ACPProfileTier.PRO, "d5", status=ACPProfileStatus.AUTH_REQUIRED)
    assert compute_quota_health(auth_req, now).health == QuotaHealth.AUTH_REQUIRED


def test_classify_acp_error_categories() -> None:
    assert classify_acp_error("HTTP 429 too many requests", rate_limit_s=900).cooldown_seconds == 900.0
    d_quota = classify_acp_error("RESOURCE_EXHAUSTED: daily quota exceeded", quota_s=3600)
    assert d_quota.category == "quota_exhausted"
    assert d_quota.cooldown_seconds == 3600.0
    d_auth = classify_acp_error("401 Unauthenticated: re-authenticate")
    assert d_auth.next_status == ACPProfileStatus.AUTH_REQUIRED


@pytest.mark.asyncio
async def test_no_cross_account_failover_on_429(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    repo = FakeACPProfileRepo(
        [
            ACPProfile("pro-1", "Pro 1", ACPProfileTier.PRO, "dir-pro-1", enabled=True),
            ACPProfile("pro-2", "Pro 2", ACPProfileTier.PRO, "dir-pro-2", enabled=False),
        ]
    )
    adapter = AntigravityACPAdapter(Settings(agy_binary=str(tmp_path / "agy.exe")), profile_repo=repo)
    (tmp_path / "agy.exe").write_text("bin", encoding="utf-8")

    attempts: list[str] = []

    async def fake_attempt(**kwargs: Any) -> AgentTaskResult:
        attempts.append(str(kwargs["app_data_dir"]))
        return AgentTaskResult(
            "antigravity-acp", AgentRole.IMPLEMENTER, "", success=False, error="429 rate limit"
        )

    monkeypatch.setattr(acp_mod, "run_acp_stdio_attempt", fake_attempt)
    sid = await adapter.start_session(tmp_path, AgentRole.IMPLEMENTER)
    events: list[DomainEvent] = []

    async def _ev(ev: DomainEvent) -> None:
        events.append(ev)

    async def _perm(_req: Any) -> bool:
        return True

    res = await adapter.run_task(sid, "Implement", AgentRole.IMPLEMENTER, _ev, _perm, "msn-1")
    assert res.success is False
    assert attempts == ["dir-pro-1"]
    assert repo.items["pro-1"].status == ACPProfileStatus.COOLDOWN
    assert repo.items["pro-2"].requests_count == 0
    assert any("Auto-switching Google accounts is disabled" in str(e.payload.get("text", "")) for e in events)


def test_router_activate_switches_single_profile_and_closes_warm() -> None:
    repo = FakeACPProfileRepo(
        [
            ACPProfile("pro-1", "Pro 1", ACPProfileTier.PRO, "dir-1", enabled=True, requests_count=32),
            ACPProfile("pro-2", "Pro 2", ACPProfileTier.PRO, "dir-2", enabled=False, requests_count=2),
        ]
    )
    closed_calls = 0

    async def _close_warm() -> None:
        nonlocal closed_calls
        closed_calls += 1

    app = FastAPI()
    app.include_router(acp_router.router)
    app.state.container = SimpleNamespace(
        acp_profile_repo=repo,
        acp_gateway=SimpleNamespace(close_warm_sessions=_close_warm),
    )
    client = TestClient(app)

    listed = client.get("/api/agents/fleet/acp-profiles").json()
    assert listed[0]["quota_health"] == "healthy"
    assert listed[0]["requests_count"] == 32
    assert "soft_quota_limit" not in listed[0]
    assert "usage_ratio" not in listed[0]

    res = client.post("/api/agents/fleet/acp-profiles/pro-2/activate")
    assert res.status_code == 200
    body = res.json()
    assert body["id"] == "pro-2"
    assert body["enabled"] is True
    assert repo.items["pro-1"].enabled is False
    assert repo.items["pro-2"].enabled is True
    assert closed_calls == 1
