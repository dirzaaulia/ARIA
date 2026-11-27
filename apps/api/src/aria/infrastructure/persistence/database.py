"""Cross-platform PostgreSQL database manager + Windows-safe LangGraph Checkpointer."""

import asyncio
import selectors
import sys
import threading
from collections.abc import AsyncIterator, Sequence
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
)
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from aria.infrastructure.config.settings import Settings
from aria.infrastructure.persistence.models import Base


class _WindowsPostgresSaverProxy(BaseCheckpointSaver[Any]):
    """Runs psycopg AsyncPostgresSaver inside a dedicated SelectorEventLoop thread on Windows.

    Keeps the main ProactorEventLoop free for ACP stdio subprocesses and FastAPI WebSockets.
    """

    def __init__(self, dsn: str) -> None:
        super().__init__()
        self._dsn = dsn
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._pool: AsyncConnectionPool[AsyncConnection[DictRow]] | None = None
        self._inner: AsyncPostgresSaver | None = None

    def start(self) -> None:
        ready = threading.Event()
        err_holder: list[BaseException] = []

        def _worker() -> None:
            loop = asyncio.SelectorEventLoop(selectors.SelectSelector())
            asyncio.set_event_loop(loop)
            self._loop = loop
            try:
                loop.run_until_complete(self._init_inner())
            except BaseException as exc:
                err_holder.append(exc)
            finally:
                ready.set()
            if not err_holder:
                loop.run_forever()
            loop.close()

        self._thread = threading.Thread(target=_worker, name="aria-langgraph-pg", daemon=True)
        self._thread.start()
        ready.wait()
        if err_holder:
            raise RuntimeError(f"Failed to start PostgresSaver thread: {err_holder[0]}") from err_holder[0]
        if self._inner is not None:
            self.serde = self._inner.serde

    async def _init_inner(self) -> None:
        pool = AsyncConnectionPool(
            conninfo=self._dsn,
            connection_class=AsyncConnection[DictRow],
            min_size=2,
            max_size=8,
            open=False,
            kwargs={"autocommit": True, "row_factory": dict_row},
        )
        await pool.open()
        saver = AsyncPostgresSaver(pool)
        await saver.setup()
        self._pool = pool
        self._inner = saver

    async def _call(self, coro: Any) -> Any:
        assert self._loop is not None
        return await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(coro, self._loop))

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        assert self._inner is not None
        return await self._call(self._inner.aget_tuple(config))

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        assert self._inner is not None

        async def _collect() -> list[CheckpointTuple]:
            assert self._inner is not None
            return [x async for x in self._inner.alist(config, filter=filter, before=before, limit=limit)]

        for item in await self._call(_collect()):
            yield item

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        assert self._inner is not None
        return await self._call(self._inner.aput(config, checkpoint, metadata, new_versions))

    async def aput_writes(
        self, config: RunnableConfig, writes: Sequence[tuple[str, Any]], task_id: str, task_path: str = ""
    ) -> None:
        assert self._inner is not None
        await self._call(self._inner.aput_writes(config, writes, task_id, task_path))

    async def adelete_thread(self, thread_id: str) -> None:
        assert self._inner is not None
        await self._call(self._inner.adelete_thread(thread_id))

    async def stop(self) -> None:
        if self._loop and self._pool:
            await self._call(self._pool.close())
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread:
            self._thread.join(timeout=3.0)


class DatabaseManager:
    """Manages SQLAlchemy asyncpg engine and LangGraph Postgres Checkpointer."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.engine: AsyncEngine = create_async_engine(
            settings.sqlalchemy_async_url, pool_size=10, max_overflow=10, echo=False
        )
        self.session_factory = async_sessionmaker(self.engine, class_=AsyncSession, expire_on_commit=False)
        self._unix_pool: AsyncConnectionPool[AsyncConnection[DictRow]] | None = None
        self._win_proxy: _WindowsPostgresSaverProxy | None = None
        self.checkpointer: BaseCheckpointSaver[Any] | None = None

    async def startup(self) -> BaseCheckpointSaver[Any]:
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
            proxy = _WindowsPostgresSaverProxy(self.settings.database_url)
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
        if self._win_proxy is not None:
            await self._win_proxy.stop()
        if self._unix_pool is not None:
            await self._unix_pool.close()
        await self.engine.dispose()
