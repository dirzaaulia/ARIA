"""Unit tests for Antigravity Multi-Profile Pro/Plus Tier-Weighted Round-Robin & Failover."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from aria.domain.acp_profiles import (
    ACPProfile,
    ACPProfileStatus,
    ACPProfileTier,
    classify_acp_error,
    select_next_acp_profile,
)
from aria.domain.entities import AgentRole, AgentTaskResult
from aria.domain.events import DomainEvent
from aria.infrastructure.acp import antigravity_adapter as acp_mod
from aria.infrastructure.acp.antigravity_adapter import AntigravityACPAdapter
from aria.infrastructure.config.settings import Settings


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
            p.cooldown_until = None
            p.consecutive_failures = 0
            p.last_error = None
        return self.items.get(profile_id)


def test_tier_weighted_round_robin_pro_before_plus() -> None:
    t0 = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
    pro1 = ACPProfile("pro-1", "Pro 1", ACPProfileTier.PRO, "dir-p1")
    pro2 = ACPProfile("pro-2", "Pro 2", ACPProfileTier.PRO, "dir-p2")
    plus1 = ACPProfile("plus-1", "Plus 1", ACPProfileTier.PLUS, "dir-pl1")
    profiles = [plus1, pro2, pro1]

    first = select_next_acp_profile(profiles, t0)
    assert first is not None and first.id == "pro-1"
    pro1.last_used_at = t0
    pro1.requests_count = 1

    second = select_next_acp_profile(profiles, t0 + timedelta(seconds=5))
    assert second is not None and second.id == "pro-2"

    # Cooldown both Pro accounts -> rotates to Plus account
    pro1.status = ACPProfileStatus.COOLDOWN
    pro1.cooldown_until = t0 + timedelta(minutes=15)
    pro2.status = ACPProfileStatus.COOLDOWN
    pro2.cooldown_until = t0 + timedelta(minutes=15)
    fallback = select_next_acp_profile(profiles, t0 + timedelta(minutes=1))
    assert fallback is not None and fallback.id == "plus-1"

    # Once Pro cooldown expires, Pro resumes priority
    recovered = select_next_acp_profile(profiles, t0 + timedelta(minutes=20))
    assert recovered is not None and recovered.tier == ACPProfileTier.PRO


def test_classify_acp_error_categories() -> None:
    assert classify_acp_error("HTTP 429 too many requests", rate_limit_s=900).cooldown_seconds == 900.0
    d_quota = classify_acp_error("RESOURCE_EXHAUSTED: daily quota exceeded", quota_s=3600)
    assert d_quota.category == "quota_exhausted"
    assert d_quota.cooldown_seconds == 3600.0
    d_auth = classify_acp_error("401 Unauthenticated: re-authenticate")
    assert d_auth.next_status == ACPProfileStatus.AUTH_REQUIRED


@pytest.mark.asyncio
async def test_same_turn_failover_across_profiles(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    repo = FakeACPProfileRepo(
        [
            ACPProfile("pro-1", "Pro 1", ACPProfileTier.PRO, "dir-pro-1"),
            ACPProfile("pro-2", "Pro 2", ACPProfileTier.PRO, "dir-pro-2"),
            ACPProfile("plus-1", "Plus 1", ACPProfileTier.PLUS, "dir-plus-1"),
        ]
    )
    adapter = AntigravityACPAdapter(Settings(agy_binary=str(tmp_path / "agy.exe")), profile_repo=repo)
    (tmp_path / "agy.exe").write_text("bin", encoding="utf-8")

    attempts: list[str] = []

    async def fake_attempt(**kwargs: Any) -> AgentTaskResult:
        app_dir = str(kwargs["app_data_dir"])
        attempts.append(app_dir)
        if app_dir == "dir-pro-1":
            return AgentTaskResult(
                "antigravity-acp", AgentRole.IMPLEMENTER, "", success=False, error="429 rate limit"
            )
        if app_dir == "dir-pro-2":
            return AgentTaskResult(
                "antigravity-acp", AgentRole.IMPLEMENTER, "", success=False, error="quota exceeded"
            )
        return AgentTaskResult(
            "antigravity-acp", AgentRole.IMPLEMENTER, "Done by Plus", files_modified=("x.py",), success=True
        )

    monkeypatch.setattr(acp_mod, "run_acp_stdio_attempt", fake_attempt)
    sid = await adapter.start_session(tmp_path, AgentRole.IMPLEMENTER)
    events: list[DomainEvent] = []

    async def _ev(ev: DomainEvent) -> None:
        events.append(ev)

    async def _perm(_req: Any) -> bool:
        return True

    res = await adapter.run_task(sid, "Implement", AgentRole.IMPLEMENTER, _ev, _perm, "msn-1")
    assert res.success is True
    assert res.content == "Done by Plus"
    assert attempts == ["dir-pro-1", "dir-pro-2", "dir-plus-1"]
    assert repo.items["pro-1"].status == ACPProfileStatus.COOLDOWN
    assert repo.items["pro-2"].status == ACPProfileStatus.COOLDOWN
    assert repo.items["plus-1"].requests_count == 1
