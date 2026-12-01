"""Persistent SHA-256 session store repository (PostgreSQL & SQLite)."""

from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from aria.infrastructure.persistence.models import AuthSessionModel


class AuthSessionRepo:
    """Persists hashed HttpOnly session IDs across server restarts."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    async def save(self, session_hash: str, expires_at: datetime) -> None:
        now = datetime.now(UTC)
        async with self._sf() as s:
            existing = await s.get(AuthSessionModel, session_hash)
            if existing is None:
                s.add(AuthSessionModel(session_hash=session_hash, expires_at=expires_at, created_at=now))
            else:
                existing.expires_at = expires_at
            await s.commit()

    async def exists_valid(self, session_hash: str, now: datetime) -> datetime | None:
        async with self._sf() as s:
            row = await s.scalar(
                select(AuthSessionModel).where(
                    AuthSessionModel.session_hash == session_hash,
                    AuthSessionModel.expires_at > now,
                )
            )
            return row.expires_at if row is not None else None

    async def delete(self, session_hash: str) -> None:
        async with self._sf() as s:
            await s.execute(delete(AuthSessionModel).where(AuthSessionModel.session_hash == session_hash))
            await s.commit()

    async def prune_expired(self, now: datetime) -> int:
        async with self._sf() as s:
            res = await s.execute(delete(AuthSessionModel).where(AuthSessionModel.expires_at <= now))
            await s.commit()
            return int(getattr(res, "rowcount", 0) or 0)
