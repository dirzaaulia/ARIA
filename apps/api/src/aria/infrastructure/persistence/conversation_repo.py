"""PostgreSQL repository implementing ConversationRepoPort for multi-turn workspace threads."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from aria.domain.entities import Conversation, ConversationMessage
from aria.infrastructure.persistence.models import ConversationMessageModel, ConversationModel


def _to_conv(row: ConversationModel) -> Conversation:
    return Conversation(
        id=row.id,
        workspace_id=row.workspace_id,
        title=row.title,
        worktree_path=row.worktree_path,
        worktree_branch=row.worktree_branch,
        acp_session_id=row.acp_session_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class PostgresConversationRepo:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    async def create_conversation(self, conv: Conversation) -> Conversation:
        async with self._sf() as s:
            s.add(
                ConversationModel(
                    id=conv.id,
                    workspace_id=conv.workspace_id,
                    title=conv.title,
                    worktree_path=conv.worktree_path,
                    worktree_branch=conv.worktree_branch,
                    acp_session_id=conv.acp_session_id,
                    created_at=conv.created_at,
                    updated_at=conv.updated_at,
                )
            )
            await s.commit()
        return conv

    async def get_conversation(self, conversation_id: str) -> Conversation | None:
        async with self._sf() as s:
            row = await s.get(ConversationModel, conversation_id)
            return _to_conv(row) if row else None

    async def list_by_workspace(self, workspace_id: str) -> list[Conversation]:
        async with self._sf() as s:
            stmt = (
                select(ConversationModel)
                .where(ConversationModel.workspace_id == workspace_id)
                .order_by(desc(ConversationModel.updated_at))
            )
            rows = (await s.execute(stmt)).scalars().all()
            return [_to_conv(r) for r in rows]

    async def update_conversation(self, conv: Conversation) -> None:
        conv.updated_at = datetime.now(UTC)
        async with self._sf() as s:
            row = await s.get(ConversationModel, conv.id)
            if row is None:
                return
            row.title = conv.title
            row.worktree_path = conv.worktree_path
            row.worktree_branch = conv.worktree_branch
            row.acp_session_id = conv.acp_session_id
            row.updated_at = conv.updated_at
            await s.commit()

    async def delete_conversation(self, conversation_id: str) -> bool:
        async with self._sf() as s:
            row = await s.get(ConversationModel, conversation_id)
            if row is None:
                return False
            await s.delete(row)
            await s.commit()
            return True

    async def append_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        mission_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ConversationMessage:
        now = datetime.now(UTC)
        async with self._sf() as s:
            msg = ConversationMessageModel(
                conversation_id=conversation_id,
                mission_id=mission_id,
                role=role,
                content=content,
                msg_meta=metadata or {},
                created_at=now,
            )
            s.add(msg)
            conv_row = await s.get(ConversationModel, conversation_id)
            if conv_row is not None:
                conv_row.updated_at = now
            await s.commit()
            await s.refresh(msg)
            return ConversationMessage(
                seq=msg.seq,
                conversation_id=msg.conversation_id,
                role=msg.role,
                content=msg.content,
                mission_id=msg.mission_id,
                metadata=dict(msg.msg_meta or {}),
                created_at=msg.created_at,
            )

    async def list_messages(self, conversation_id: str, limit: int = 100) -> list[ConversationMessage]:
        async with self._sf() as s:
            stmt = (
                select(ConversationMessageModel)
                .where(ConversationMessageModel.conversation_id == conversation_id)
                .order_by(ConversationMessageModel.seq)
                .limit(limit)
            )
            rows = (await s.execute(stmt)).scalars().all()
            return [
                ConversationMessage(
                    seq=r.seq,
                    conversation_id=r.conversation_id,
                    role=r.role,
                    content=r.content,
                    mission_id=r.mission_id,
                    metadata=dict(r.msg_meta or {}),
                    created_at=r.created_at,
                )
                for r in rows
            ]
