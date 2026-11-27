"""PostgreSQL repositories for Workspaces and Human Approval Gates."""

from typing import Any

from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from aria.domain.entities import ApprovalRequest, ApprovalStatus
from aria.infrastructure.persistence.models import ApprovalModel, WorkspaceModel


class PostgresApprovalRepo:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    async def get_approval(self, approval_id: str) -> ApprovalRequest | None:
        async with self._sf() as s:
            row = await s.get(ApprovalModel, approval_id)
            if row is None:
                return None
            return ApprovalRequest(
                id=row.id,
                mission_id=row.mission_id,
                action_type=row.action_type,
                title=row.title,
                details=dict(row.details or {}),
                risk_level=row.risk_level,
                status=ApprovalStatus(row.status),
                decision_note=row.decision_note,
                created_at=row.created_at,
            )

    async def create_approval(self, req: ApprovalRequest) -> ApprovalRequest:
        async with self._sf() as s:
            s.add(
                ApprovalModel(
                    id=req.id,
                    mission_id=req.mission_id,
                    action_type=req.action_type,
                    title=req.title,
                    details=req.details,
                    risk_level=req.risk_level,
                    status=req.status.value,
                    decision_note=req.decision_note,
                    created_at=req.created_at,
                )
            )
            await s.commit()
        return req

    async def resolve_approval(
        self, approval_id: str, status: ApprovalStatus, note: str = ""
    ) -> ApprovalRequest | None:
        async with self._sf() as s:
            row = await s.get(ApprovalModel, approval_id)
            if row is None:
                return None
            row.status = status.value
            row.decision_note = note
            await s.commit()
            return ApprovalRequest(
                id=row.id,
                mission_id=row.mission_id,
                action_type=row.action_type,
                title=row.title,
                details=dict(row.details or {}),
                risk_level=row.risk_level,
                status=ApprovalStatus(row.status),
                decision_note=row.decision_note,
                created_at=row.created_at,
            )

    async def list_pending(self, mission_id: str | None = None) -> list[ApprovalRequest]:
        async with self._sf() as s:
            stmt = select(ApprovalModel).where(ApprovalModel.status == ApprovalStatus.PENDING.value)
            if mission_id:
                stmt = stmt.where(ApprovalModel.mission_id == mission_id)
            stmt = stmt.order_by(desc(ApprovalModel.created_at))
            rows = (await s.execute(stmt)).scalars().all()
            return [
                ApprovalRequest(
                    id=r.id,
                    mission_id=r.mission_id,
                    action_type=r.action_type,
                    title=r.title,
                    details=dict(r.details or {}),
                    risk_level=r.risk_level,
                    status=ApprovalStatus(r.status),
                    decision_note=r.decision_note,
                    created_at=r.created_at,
                )
                for r in rows
            ]


class PostgresWorkspaceRepo:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    async def upsert(
        self,
        workspace_id: str,
        name: str,
        path: str,
        default_branch: str = "main",
        stack: str = "auto",
    ) -> dict[str, Any]:
        async with self._sf() as s:
            stmt = select(WorkspaceModel).where(
                or_(WorkspaceModel.id == workspace_id, WorkspaceModel.path == path)
            )
            row = (await s.execute(stmt)).scalar_one_or_none()
            if row is None:
                row = WorkspaceModel(
                    id=workspace_id,
                    name=name,
                    path=path,
                    default_branch=default_branch,
                    stack=stack,
                )
                s.add(row)
            else:
                row.name = name
                row.path = path
                row.default_branch = default_branch
                row.stack = stack
            await s.commit()
            return {
                "id": row.id,
                "name": row.name,
                "path": row.path,
                "default_branch": row.default_branch,
                "stack": row.stack,
            }

    async def list_all(self) -> list[dict[str, Any]]:
        async with self._sf() as s:
            rows = (await s.execute(select(WorkspaceModel).order_by(WorkspaceModel.name))).scalars().all()
            return [
                {
                    "id": r.id,
                    "name": r.name,
                    "path": r.path,
                    "default_branch": r.default_branch,
                    "stack": r.stack,
                }
                for r in rows
            ]

    async def get(self, workspace_id: str) -> dict[str, Any] | None:
        async with self._sf() as s:
            row = await s.get(WorkspaceModel, workspace_id)
            if row is None:
                return None
            return {
                "id": row.id,
                "name": row.name,
                "path": row.path,
                "default_branch": row.default_branch,
                "stack": row.stack,
            }

    async def delete(self, workspace_id: str) -> bool:
        async with self._sf() as s:
            row = await s.get(WorkspaceModel, workspace_id)
            if row is None:
                return False
            await s.delete(row)
            await s.commit()
            return True
