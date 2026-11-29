"""Warm Antigravity CLI (`agy acp`) stdio session pool for low-latency multi-turn reuse."""

import asyncio
import contextlib
import logging
import os
import time
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from acp import Client, spawn_agent_process
from acp.schema import (
    McpServerStdio,
    PermissionOption,
    ReadTextFileResponse,
    RequestPermissionResponse,
    ToolCallUpdate,
    WriteTextFileResponse,
)

from aria.infrastructure.acp.acp_client_handler import BridgeACPClient

logger = logging.getLogger("aria.acp_pool")


class DelegatingACPClient:
    """Forwards ACP callbacks to whichever BridgeACPClient currently owns the pooled session."""

    def __init__(self) -> None:
        self.active: BridgeACPClient | None = None

    async def session_update(self, session_id: str, update: Any, **kwargs: Any) -> None:
        if self.active is not None:
            await self.active.session_update(session_id, update, **kwargs)

    async def request_permission(
        self, session_id: str, tool_call: ToolCallUpdate, options: list[PermissionOption], **kwargs: Any
    ) -> RequestPermissionResponse:
        assert self.active is not None
        return await self.active.request_permission(session_id, tool_call, options, **kwargs)

    async def read_text_file(self, path: str, session_id: str, **kwargs: Any) -> ReadTextFileResponse:
        assert self.active is not None
        return await self.active.read_text_file(path, session_id, **kwargs)

    async def write_text_file(
        self, content: str, path: str, session_id: str, **kwargs: Any
    ) -> WriteTextFileResponse:
        assert self.active is not None
        return await self.active.write_text_file(content, path, session_id, **kwargs)

    def on_connect(self, conn: Any) -> None:
        if self.active is not None:
            self.active.on_connect(conn)


@dataclass
class WarmACPEntry:
    key: tuple[str, str]
    stack: AsyncExitStack
    conn: Any
    proc: Any
    acp_session_id: str
    proxy: DelegatingACPClient
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    last_used: float = field(default_factory=time.monotonic)


class WarmACPSessionPool:
    """Reuses initialized `agy acp` processes keyed by `(app_data_dir, resolved_cwd)`."""

    def __init__(self, idle_ttl_s: float = 600.0, max_warm: int = 4) -> None:
        self._idle_ttl_s = idle_ttl_s
        self._max_warm = max(1, max_warm)
        self._entries: dict[tuple[str, str], WarmACPEntry] = {}
        self._guard = asyncio.Lock()

    def warm_count(self) -> int:
        return sum(1 for e in self._entries.values() if e.proc.returncode is None)

    async def _close_entry(self, entry: WarmACPEntry) -> None:
        with contextlib.suppress(Exception):
            if entry.proc.returncode is None:
                entry.proc.terminate()
        with contextlib.suppress(Exception):
            await entry.stack.aclose()

    async def evict_idle(self) -> int:
        now = time.monotonic()
        stale: list[WarmACPEntry] = []
        async with self._guard:
            for k, entry in list(self._entries.items()):
                dead = entry.proc.returncode is not None
                expired = (now - entry.last_used) > self._idle_ttl_s
                if (dead or expired) and not entry.lock.locked():
                    stale.append(self._entries.pop(k))
        for entry in stale:
            await self._close_entry(entry)
        return len(stale)

    async def invalidate(self, key: tuple[str, str]) -> None:
        entry: WarmACPEntry | None = None
        async with self._guard:
            entry = self._entries.pop(key, None)
        if entry is not None:
            await self._close_entry(entry)

    async def close_all(self) -> None:
        async with self._guard:
            items = list(self._entries.values())
            self._entries.clear()
        for entry in items:
            await self._close_entry(entry)

    async def acquire(
        self,
        *,
        exe: Path,
        app_data_dir: str,
        cwd: Path,
        mcp_servers: list[McpServerStdio],
    ) -> WarmACPEntry:
        await self.evict_idle()
        key = (app_data_dir, str(cwd.resolve()))
        async with self._guard:
            if existing := self._entries.get(key):
                if existing.proc.returncode is None:
                    existing.last_used = time.monotonic()
                    return existing
                self._entries.pop(key, None)
                await self._close_entry(existing)

            while len(self._entries) >= self._max_warm:
                unlocked = [e for e in self._entries.values() if not e.lock.locked()]
                if not unlocked:
                    break
                oldest = min(unlocked, key=lambda e: e.last_used)
                self._entries.pop(oldest.key, None)
                await self._close_entry(oldest)

        proxy = DelegatingACPClient()
        stack = AsyncExitStack()
        try:
            args = ["acp", "--stdio", f"--app-data-dir={app_data_dir}"]
            conn, proc = await stack.enter_async_context(
                spawn_agent_process(
                    lambda _conn: proxy if isinstance(proxy, Client) else proxy,  # type: ignore[arg-type]
                    str(exe),
                    *args,
                    env=dict(os.environ),
                    cwd=str(cwd),
                )
            )
            await conn.initialize(protocol_version=1)
            sess = await conn.new_session(cwd=str(cwd), mcp_servers=list(mcp_servers))
            entry = WarmACPEntry(
                key=key,
                stack=stack,
                conn=conn,
                proc=proc,
                acp_session_id=sess.session_id,
                proxy=proxy,
            )
            async with self._guard:
                self._entries[key] = entry
            return entry
        except Exception:
            with contextlib.suppress(Exception):
                await stack.aclose()
            raise
