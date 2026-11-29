"""PostgreSQL repository & seed helper for Antigravity multi-profile pool."""

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from aria.domain.acp_profiles import ACPProfile, ACPProfileStatus, ACPProfileTier
from aria.infrastructure.config.settings import Settings
from aria.infrastructure.persistence.models import ACPProfileModel


def _to_entity(row: ACPProfileModel) -> ACPProfile:
    return ACPProfile(
        id=row.id,
        label=row.label,
        tier=ACPProfileTier(row.tier),
        app_data_dir=row.app_data_dir,
        priority=int(row.priority),
        enabled=bool(row.enabled),
        status=ACPProfileStatus(row.status),
        requests_count=int(row.requests_count),
        consecutive_failures=int(row.consecutive_failures),
        cooldown_until=row.cooldown_until,
        last_used_at=row.last_used_at,
        last_error=row.last_error,
    )


def parse_profile_specs(raw: str) -> list[ACPProfile]:
    raw_s = raw.strip()
    if not raw_s:
        return []
    out: list[ACPProfile] = []
    if raw_s.startswith("["):
        for item in json.loads(raw_s):
            if not isinstance(item, dict) or not item.get("id"):
                continue
            tier = ACPProfileTier(str(item.get("tier", "pro")).lower())
            out.append(
                ACPProfile(
                    id=str(item["id"]).strip(),
                    label=str(item.get("label") or item["id"]),
                    tier=tier,
                    app_data_dir=str(item.get("app_data_dir") or item["id"]),
                    priority=int(item.get("priority", 80 if tier == ACPProfileTier.PRO else 50)),
                )
            )
        return out
    for part in raw_s.split(","):
        segs = [s.strip() for s in part.strip().split(":")]
        if len(segs) < 3:
            continue
        pid, raw_tier, app_dir = segs[0], segs[1].lower(), segs[2]
        tier = ACPProfileTier(raw_tier)
        out.append(
            ACPProfile(
                id=pid,
                label=segs[3] if len(segs) > 3 else pid,
                tier=tier,
                app_data_dir=app_dir,
                priority=80 if tier == ACPProfileTier.PRO else 50,
            )
        )
    return out


class PostgresACPProfileRepo:
    """Stores Antigravity CLI profiles, tier metadata & cooldown state in Postgres."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    async def list_profiles(self) -> list[ACPProfile]:
        stmt = select(ACPProfileModel).order_by(ACPProfileModel.tier, ACPProfileModel.id)
        async with self._sf() as s:
            rows = (await s.execute(stmt)).scalars().all()
        return [_to_entity(r) for r in rows]

    async def get_profile(self, profile_id: str) -> ACPProfile | None:
        async with self._sf() as s:
            row = await s.get(ACPProfileModel, profile_id)
            return _to_entity(row) if row is not None else None

    async def upsert_profile(self, profile: ACPProfile) -> ACPProfile:
        now = datetime.now(UTC)
        async with self._sf() as s:
            row = await s.get(ACPProfileModel, profile.id)
            if row is None:
                row = ACPProfileModel(
                    id=profile.id,
                    label=profile.label,
                    tier=profile.tier.value,
                    app_data_dir=profile.app_data_dir,
                    priority=profile.priority,
                    enabled=profile.enabled,
                    status=profile.status.value,
                    requests_count=profile.requests_count,
                    consecutive_failures=profile.consecutive_failures,
                    cooldown_until=profile.cooldown_until,
                    last_used_at=profile.last_used_at,
                    last_error=profile.last_error,
                    updated_at=now,
                )
                s.add(row)
            else:
                row.label = profile.label
                row.tier = profile.tier.value
                row.app_data_dir = profile.app_data_dir
                row.priority = profile.priority
                row.enabled = profile.enabled
                row.updated_at = now
            await s.commit()
            return _to_entity(row)

    async def delete_profile(self, profile_id: str) -> bool:
        async with self._sf() as s:
            row = await s.get(ACPProfileModel, profile_id)
            if row is None:
                return False
            await s.delete(row)
            await s.commit()
            return True

    async def record_usage(self, profile_id: str) -> None:
        now = datetime.now(UTC)
        async with self._sf() as s:
            row = await s.get(ACPProfileModel, profile_id)
            if row is None:
                return
            row.requests_count += 1
            row.consecutive_failures = 0
            row.status = ACPProfileStatus.ACTIVE.value
            row.cooldown_until = None
            row.last_error = None
            row.last_used_at = now
            row.updated_at = now
            await s.commit()

    async def record_failure(
        self,
        profile_id: str,
        status: ACPProfileStatus,
        cooldown_seconds: float,
        error: str,
    ) -> None:
        now = datetime.now(UTC)
        async with self._sf() as s:
            row = await s.get(ACPProfileModel, profile_id)
            if row is None:
                return
            row.consecutive_failures += 1
            row.status = status.value
            row.cooldown_until = now + timedelta(seconds=cooldown_seconds) if cooldown_seconds > 0 else None
            row.last_error = error[:400]
            row.last_used_at = now
            row.updated_at = now
            await s.commit()

    async def reset_health(self, profile_id: str) -> ACPProfile | None:
        now = datetime.now(UTC)
        async with self._sf() as s:
            row = await s.get(ACPProfileModel, profile_id)
            if row is None:
                return None
            row.status = ACPProfileStatus.ACTIVE.value
            row.consecutive_failures = 0
            row.cooldown_until = None
            row.last_error = None
            row.updated_at = now
            await s.commit()
            return _to_entity(row)

    async def seed_default_profiles(self, settings: Settings) -> int:
        existing = await self.list_profiles()
        parsed = parse_profile_specs(settings.agy_profiles)
        if parsed:
            count = 0
            existing_ids = {p.id for p in existing}
            for item in parsed:
                if item.id not in existing_ids:
                    await self.upsert_profile(item)
                    count += 1
            return count
        if existing:
            return 0
        await self.upsert_profile(
            ACPProfile(
                id="default",
                label="Default Antigravity CLI",
                tier=ACPProfileTier.PRO,
                app_data_dir=settings.agy_app_data_dir,
                priority=80,
            )
        )
        return 1
