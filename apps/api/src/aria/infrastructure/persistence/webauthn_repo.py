"""Repository for owner-only WebAuthn Passkey credentials (PostgreSQL & SQLite)."""

from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from aria.infrastructure.persistence.models import WebAuthnCredentialModel


class WebAuthnRepo:
    """Persists registered owner WebAuthn public keys and sign counts."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    async def list_all(self) -> list[WebAuthnCredentialModel]:
        async with self._sf() as s:
            rows = (
                (
                    await s.execute(
                        select(WebAuthnCredentialModel).order_by(WebAuthnCredentialModel.created_at)
                    )
                )
                .scalars()
                .all()
            )
            return list(rows)

    async def count(self) -> int:
        async with self._sf() as s:
            val = await s.scalar(select(func.count()).select_from(WebAuthnCredentialModel))
            return int(val or 0)

    async def get(self, cred_id: str) -> WebAuthnCredentialModel | None:
        async with self._sf() as s:
            return await s.get(WebAuthnCredentialModel, cred_id)

    async def save(
        self,
        cred_id: str,
        label: str,
        public_key: bytes,
        sign_count: int,
        transports: list[str] | None = None,
    ) -> WebAuthnCredentialModel:
        now = datetime.now(UTC)
        async with self._sf() as s:
            row = WebAuthnCredentialModel(
                id=cred_id,
                label=(label.strip() or "Owner Device")[:120],
                public_key=public_key,
                sign_count=sign_count,
                transports=list(transports or []),
                created_at=now,
            )
            s.add(row)
            await s.commit()
            return row

    async def update_sign_count(self, cred_id: str, sign_count: int) -> None:
        async with self._sf() as s:
            row = await s.get(WebAuthnCredentialModel, cred_id)
            if row is not None:
                row.sign_count = sign_count
                row.last_used_at = datetime.now(UTC)
                await s.commit()

    async def delete(self, cred_id: str) -> bool:
        async with self._sf() as s:
            res = await s.execute(
                delete(WebAuthnCredentialModel).where(WebAuthnCredentialModel.id == cred_id)
            )
            await s.commit()
            return int(getattr(res, "rowcount", 0) or 0) > 0
