"""PostgreSQL repository & seed helper for Antigravity Policy-Safe Single-Active Profile Pool."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from aria.domain.acp_profiles import (
    ACPProfile,
    ACPProfileStatus,
    ACPProfileTier,
    parse_profile_specs,
    pick_primary_active_profile,
)
from aria.infrastructure.config.settings import Settings
from aria.infrastructure.persistence.models import ACPProfileModel

parse_profile_specs = parse_profile_specs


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


class PostgresACPProfileRepo:
    """Stores Antigravity CLI profiles, single-active flag & cooldown state in Postgres."""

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

    async def activate_profile(self, profile_id: str) -> ACPProfile | None:
        now = datetime.now(UTC)
        stmt = select(ACPProfileModel).order_by(ACPProfileModel.tier, ACPProfileModel.id)
        async with self._sf() as s:
            rows = list((await s.execute(stmt)).scalars().all())
            target = next((r for r in rows if r.id == profile_id), None)
            if target is None:
                return None
            for row in rows:
                row.enabled = row.id == profile_id
                row.updated_at = now
            expired_cooldown = target.status == ACPProfileStatus.COOLDOWN.value and (
                target.cooldown_until is None or target.cooldown_until <= now
            )
            if target.status == ACPProfileStatus.DISABLED.value or expired_cooldown:
                target.status = ACPProfileStatus.ACTIVE.value
                target.cooldown_until = None
                target.last_error = None
            await s.commit()
            return _to_entity(target)

    async def enforce_single_active(self) -> str | None:
        now = datetime.now(UTC)
        stmt = select(ACPProfileModel).order_by(ACPProfileModel.tier, ACPProfileModel.id)
        async with self._sf() as s:
            rows = list((await s.execute(stmt)).scalars().all())
            enabled_rows = [r for r in rows if r.enabled]
            if len(enabled_rows) <= 1:
                return enabled_rows[0].id if enabled_rows else None
            winner = pick_primary_active_profile([_to_entity(r) for r in enabled_rows])
            winner_id = winner.id if winner is not None else enabled_rows[0].id
            for row in enabled_rows:
                row.enabled = row.id == winner_id
                row.updated_at = now
            await s.commit()
            return winner_id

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
            row.requests_count = 0
            row.consecutive_failures = 0
            row.cooldown_until = None
            row.last_error = None
            row.updated_at = now
            await s.commit()
            return _to_entity(row)

    async def seed_default_profiles(self, settings: Settings) -> int:
        existing = await self.list_profiles()
        has_enabled = any(p.enabled for p in existing)
        parsed = parse_profile_specs(settings.agy_profiles)
        if parsed:
            count = 0
            existing_ids = {p.id for p in existing}
            for item in parsed:
                if item.id not in existing_ids:
                    if has_enabled:
                        item.enabled = False
                    elif item.enabled:
                        has_enabled = True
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
                enabled=True,
            )
        )
        return 1
