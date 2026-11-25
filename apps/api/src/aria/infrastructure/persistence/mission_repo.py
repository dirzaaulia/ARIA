"""PostgreSQL repository implementing MissionRepoPort and MissionEvent persistence."""

from datetime import UTC, datetime

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from aria.domain.entities import AgentRole, ExecutionMode, Mission, MissionStatus
from aria.domain.events import DomainEvent, EventKind
from aria.infrastructure.persistence.models import MissionEventModel, MissionModel


def _to_mission(row: MissionModel) -> Mission:
    return Mission(
        id=row.id,
        workspace_id=row.workspace_id,
        conversation_id=row.conversation_id,
        objective=row.objective,
        mode=ExecutionMode(row.mode),
        status=MissionStatus(row.status),
        plan_steps=list(row.plan_steps or []),
        active_roles=[AgentRole(r) for r in (row.active_roles or [])],
        worktree_path=row.worktree_path,
        worktree_branch=row.worktree_branch,
        final_output=row.final_output,
        error=row.error,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class PostgresMissionRepo:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    async def create_mission(self, mission: Mission) -> Mission:
        async with self._sf() as s:
            row = MissionModel(
                id=mission.id,
                workspace_id=mission.workspace_id,
                conversation_id=mission.conversation_id,
                objective=mission.objective,
                mode=mission.mode.value,
                status=mission.status.value,
                plan_steps=mission.plan_steps,
                active_roles=[r.value for r in mission.active_roles],
                worktree_path=mission.worktree_path,
                worktree_branch=mission.worktree_branch,
                final_output=mission.final_output,
                error=mission.error,
                created_at=mission.created_at,
                updated_at=mission.updated_at,
            )
            s.add(row)
            await s.commit()
        return mission

    async def update_mission(self, mission: Mission) -> None:
        mission.updated_at = datetime.now(UTC)
        async with self._sf() as s:
            row = await s.get(MissionModel, mission.id)
            if row is None:
                return
            row.status = mission.status.value
            row.plan_steps = mission.plan_steps
            row.active_roles = [r.value for r in mission.active_roles]
            row.worktree_path = mission.worktree_path
            row.worktree_branch = mission.worktree_branch
            row.final_output = mission.final_output
            row.error = mission.error
            row.updated_at = mission.updated_at
            await s.commit()

    async def get_mission(self, mission_id: str) -> Mission | None:
        async with self._sf() as s:
            row = await s.get(MissionModel, mission_id)
            return _to_mission(row) if row else None

    async def list_missions(self, limit: int = 30) -> list[Mission]:
        async with self._sf() as s:
            stmt = select(MissionModel).order_by(desc(MissionModel.created_at)).limit(limit)
            rows = (await s.execute(stmt)).scalars().all()
            return [_to_mission(r) for r in rows]

    async def append_event(self, event: DomainEvent) -> None:
        async with self._sf() as s:
            s.add(
                MissionEventModel(
                    mission_id=event.mission_id,
                    kind=event.kind.value,
                    agent_role=event.agent_role,
                    payload=event.payload,
                    created_at=event.timestamp,
                )
            )
            await s.commit()

    async def list_events(self, mission_id: str) -> list[DomainEvent]:
        async with self._sf() as s:
            stmt = (
                select(MissionEventModel)
                .where(MissionEventModel.mission_id == mission_id)
                .order_by(MissionEventModel.seq)
            )
            rows = (await s.execute(stmt)).scalars().all()
            return [
                DomainEvent(
                    mission_id=r.mission_id,
                    kind=EventKind(r.kind),
                    payload=dict(r.payload or {}),
                    agent_role=r.agent_role,
                    timestamp=r.created_at,
                )
                for r in rows
            ]
