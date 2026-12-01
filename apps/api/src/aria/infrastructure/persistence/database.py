"""Cross-platform dual DatabaseManager supporting PostgreSQL+pgvector and Embedded SQLite."""

import asyncio
import sys
from pathlib import Path
from typing import Any

import aiosqlite
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from aria.infrastructure.config.settings import Settings
from aria.infrastructure.persistence.models import Base
from aria.infrastructure.persistence.win_checkpointer import WindowsPostgresSaverProxy


def _sqlite_paths(database_url: str) -> tuple[Path | None, str]:
    raw = database_url.strip()
    if ":memory:" in raw:
        return None, ":memory:"
    path_str = raw.split(":///", 1)[-1] if ":///" in raw else raw.split("://", 1)[-1]
    db_path = Path(path_str).expanduser()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    ckpt_path = db_path.parent / f"{db_path.stem}_checkpoints{db_path.suffix or '.db'}"
    return db_path, str(ckpt_path)


class DatabaseManager:
    """Manages SQLAlchemy async engine and LangGraph Postgres/SQLite Checkpointer."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.is_sqlite = settings.is_sqlite
        if self.is_sqlite:
            db_path, _ = _sqlite_paths(settings.database_url)
            self.engine: AsyncEngine = create_async_engine(settings.sqlalchemy_async_url, echo=False)
            is_memory = db_path is None

            @event.listens_for(self.engine.sync_engine, "connect")
            def _configure_sqlite_conn(dbapi_conn: Any, _rec: Any) -> None:
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA foreign_keys=ON")
                cur.execute("PRAGMA busy_timeout=5000")
                cur.execute("PRAGMA synchronous=NORMAL")
                if not is_memory:
                    cur.execute("PRAGMA journal_mode=WAL")
                cur.close()
        else:
            self.engine = create_async_engine(
                settings.sqlalchemy_async_url, pool_size=10, max_overflow=10, echo=False
            )
        self.session_factory = async_sessionmaker(self.engine, class_=AsyncSession, expire_on_commit=False)
        self._unix_pool: AsyncConnectionPool[AsyncConnection[DictRow]] | None = None
        self._win_proxy: WindowsPostgresSaverProxy | None = None
        self._sqlite_ckpt_conn: aiosqlite.Connection | None = None
        self.checkpointer: BaseCheckpointSaver[Any] | None = None

    async def startup(self) -> BaseCheckpointSaver[Any]:
        if self.is_sqlite:
            db_path, ckpt_path = _sqlite_paths(self.settings.database_url)
            async with self.engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            ckpt_conn = await aiosqlite.connect(ckpt_path)
            await ckpt_conn.execute("PRAGMA busy_timeout=5000")
            await ckpt_conn.execute("PRAGMA synchronous=NORMAL")
            if db_path is not None and ckpt_path != ":memory:":
                await ckpt_conn.execute("PRAGMA journal_mode=WAL")
            sqlite_saver = AsyncSqliteSaver(ckpt_conn)
            await sqlite_saver.setup()
            self._sqlite_ckpt_conn = ckpt_conn
            self.checkpointer = sqlite_saver
            return sqlite_saver

        async with self.engine.begin() as conn:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            has_alembic = await conn.scalar(text("SELECT to_regclass('public.alembic_version')"))
            if has_alembic is None:
                await conn.run_sync(Base.metadata.create_all)
                await conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_memories_fts ON memories "
                        "USING GIN (to_tsvector('english', title || ' ' || content))"
                    )
                )

        if sys.platform == "win32":
            proxy = WindowsPostgresSaverProxy(self.settings.database_url)
            await asyncio.to_thread(proxy.start)
            self._win_proxy = proxy
            self.checkpointer = proxy
            return proxy

        pool = AsyncConnectionPool(
            conninfo=self.settings.database_url,
            connection_class=AsyncConnection[DictRow],
            min_size=2,
            max_size=10,
            open=False,
            kwargs={"autocommit": True, "row_factory": dict_row},
        )
        await pool.open()
        saver = AsyncPostgresSaver(pool)
        await saver.setup()
        self._unix_pool = pool
        self.checkpointer = saver
        return saver

    async def shutdown(self) -> None:
        if self._sqlite_ckpt_conn is not None:
            await self._sqlite_ckpt_conn.close()
            self._sqlite_ckpt_conn = None
        if self._win_proxy is not None:
            await self._win_proxy.stop()
        if self._unix_pool is not None:
            await self._unix_pool.close()
        await self.engine.dispose()
