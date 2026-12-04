"""SQLAlchemy model & repository for recurring scheduled missions."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import Boolean, String, Text, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from aria.domain.schedule import ScheduledMission, compute_next_run
from aria.infrastructure.persistence.models import Base, UTCDateTime


class ScheduledMissionModel(Base):
    __tablename__ = "scheduled_missions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    cron_expr: Mapped[str] = mapped_column(String(64), nullable=False)
    mode: Mapped[str] = mapped_column(String(24), default="mission")
    engine: Mapped[str] = mapped_column(String(24), default="auto")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_status: Mapped[str] = mapped_column(String(64), default="")
    last_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=lambda: datetime.now(UTC))


def _to_entity(row: ScheduledMissionModel) -> ScheduledMission:
    return ScheduledMission(
        id=row.id,
        name=row.name,
        workspace_id=row.workspace_id,
        prompt=row.prompt,
        cron_expr=row.cron_expr,
        mode=row.mode,
        engine=row.engine,
        enabled=row.enabled,
        last_status=row.last_status,
        last_run_at=row.last_run_at,
        next_run_at=row.next_run_at,
    )


class ScheduleRepo:
    def __init__(self, sf: async_sessionmaker[AsyncSession]) -> None:
        self._sf = sf

    async def list_all(self) -> list[ScheduledMission]:
        async with self._sf() as s:
            stmt = select(ScheduledMissionModel).order_by(ScheduledMissionModel.created_at)
            rows = (await s.execute(stmt)).scalars()
            return [_to_entity(r) for r in rows]

    async def get(self, sched_id: str) -> ScheduledMission | None:
        async with self._sf() as s:
            row = await s.get(ScheduledMissionModel, sched_id)
            return _to_entity(row) if row else None

    async def create(
        self,
        name: str,
        workspace_id: str,
        prompt: str,
        cron_expr: str,
        mode: str = "mission",
        engine: str = "auto",
    ) -> ScheduledMission:
        now = datetime.now(UTC)
        nxt = compute_next_run(cron_expr, now)
        row = ScheduledMissionModel(
            id=f"sch-{uuid.uuid4().hex[:10]}",
            name=name.strip() or "Scheduled Task",
            workspace_id=workspace_id,
            prompt=prompt.strip(),
            cron_expr=cron_expr.strip(),
            mode=mode,
            engine=engine,
            enabled=True,
            next_run_at=nxt,
            created_at=now,
        )
        async with self._sf() as s:
            s.add(row)
            await s.commit()
            return _to_entity(row)

    async def toggle(self, sched_id: str) -> ScheduledMission | None:
        async with self._sf() as s:
            row = await s.get(ScheduledMissionModel, sched_id)
            if row is None:
                return None
            row.enabled = not row.enabled
            if row.enabled:
                row.next_run_at = compute_next_run(row.cron_expr, datetime.now(UTC))
            await s.commit()
            return _to_entity(row)

    async def delete(self, sched_id: str) -> bool:
        async with self._sf() as s:
            row = await s.get(ScheduledMissionModel, sched_id)
            if row is None:
                return False
            await s.delete(row)
            await s.commit()
            return True

    async def list_due(self, now: datetime | None = None) -> list[ScheduledMission]:
        ref = now or datetime.now(UTC)
        async with self._sf() as s:
            rows = (
                await s.execute(
                    select(ScheduledMissionModel).where(
                        ScheduledMissionModel.enabled.is_(True),
                        ScheduledMissionModel.next_run_at.is_not(None),
                        ScheduledMissionModel.next_run_at <= ref,
                    )
                )
            ).scalars()
            return [_to_entity(r) for r in rows]

    async def mark_ran(self, sched_id: str, status_text: str) -> None:
        now = datetime.now(UTC)
        async with self._sf() as s:
            row = await s.get(ScheduledMissionModel, sched_id)
            if row is None:
                return
            row.last_run_at = now
            row.last_status = status_text[:64]
            row.next_run_at = compute_next_run(row.cron_expr, now)
            await s.commit()
