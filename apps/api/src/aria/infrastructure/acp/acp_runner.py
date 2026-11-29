"""Low-level `agy acp` stdio process spawner with Warm Session Pool support."""

import asyncio
import logging
import os
import shutil
import sys
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from acp import Client, spawn_agent_process
from acp.schema import McpServerStdio, TextContentBlock

from aria.domain.entities import AgentRole, AgentTaskResult
from aria.domain.events import DomainEvent
from aria.domain.ports import ApprovalCallback
from aria.infrastructure.acp.acp_client_handler import BridgeACPClient
from aria.infrastructure.acp.acp_pool import WarmACPSessionPool

logger = logging.getLogger("aria.acp_adapter")


def resolve_agy_binary(configured: str = "") -> Path | None:
    if configured and Path(configured).exists():
        return Path(configured)
    found = shutil.which("agy")
    if found:
        return Path(found)
    if sys.platform == "win32":
        win_default = Path.home() / "AppData" / "Local" / "agy" / "bin" / "agy.exe"
        if win_default.exists():
            return win_default
    else:
        for candidate in (
            Path.home() / ".local" / "bin" / "agy",
            Path.home() / ".agy" / "bin" / "agy",
            Path("/opt/homebrew/bin/agy"),
            Path("/usr/local/bin/agy"),
        ):
            if candidate.exists():
                return candidate
    return None


async def _drive_prompt(
    *,
    conn: Any,
    acp_session_id: str,
    prompt: str,
    handler: BridgeACPClient,
    cancel_ev: asyncio.Event,
    timeout_s: float,
    role: AgentRole,
    on_abort: Callable[[], Awaitable[None]],
) -> AgentTaskResult:
    prompt_task = asyncio.create_task(
        conn.prompt(session_id=acp_session_id, prompt=[TextContentBlock(type="text", text=prompt)])
    )
    cancel_task = asyncio.create_task(cancel_ev.wait())
    done, pending = await asyncio.wait(
        {prompt_task, cancel_task}, timeout=timeout_s, return_when=asyncio.FIRST_COMPLETED
    )
    for p in pending:
        p.cancel()
    if cancel_task in done or prompt_task not in done:
        await on_abort()
        reason = "Cancelled by user" if cancel_ev.is_set() else "ACP task timed out"
        return AgentTaskResult(
            agent_id="antigravity-acp",
            role=role,
            content="",
            files_modified=tuple(handler.files_modified),
            success=False,
            error=reason,
        )
    await prompt_task
    await handler.flush_buffers(acp_session_id)
    await handler.finalize_open_calls()
    return AgentTaskResult(
        agent_id="antigravity-acp",
        role=role,
        content="".join(handler.collected_chunks).strip() or "Completed via agy acp.",
        files_modified=tuple(handler.files_modified),
        success=True,
    )


async def run_acp_stdio_attempt(
    *,
    exe: Path,
    app_data_dir: str,
    cwd: Path,
    mcp_servers: list[McpServerStdio],
    prompt: str,
    role: AgentRole,
    on_event: Callable[[DomainEvent], Awaitable[None]],
    on_permission: ApprovalCallback,
    mission_id: str,
    cancel_ev: asyncio.Event,
    timeout_s: float,
    pool: WarmACPSessionPool | None = None,
) -> AgentTaskResult:
    handler = BridgeACPClient(mission_id, role, cwd, on_event, on_permission)
    if pool is not None:
        entry = None
        try:
            entry = await pool.acquire(exe=exe, app_data_dir=app_data_dir, cwd=cwd, mcp_servers=mcp_servers)
            async with entry.lock:
                entry.proxy.active = handler
                try:
                    res = await _drive_prompt(
                        conn=entry.conn,
                        acp_session_id=entry.acp_session_id,
                        prompt=prompt,
                        handler=handler,
                        cancel_ev=cancel_ev,
                        timeout_s=timeout_s,
                        role=role,
                        on_abort=lambda: pool.invalidate(entry.key),
                    )
                    if res.success:
                        entry.last_used = time.monotonic()
                    return res
                finally:
                    entry.proxy.active = None
        except Exception as exc:
            logger.exception("Pooled ACP execution failed (%s)", app_data_dir)
            if entry is not None:
                await pool.invalidate(entry.key)
            return AgentTaskResult(
                agent_id="antigravity-acp",
                role=role,
                content="",
                files_modified=tuple(handler.files_modified),
                success=False,
                error=str(exc),
            )

    args = ["acp", "--stdio", f"--app-data-dir={app_data_dir}"]
    try:
        async with spawn_agent_process(
            lambda _conn: handler if isinstance(handler, Client) else handler,  # type: ignore[arg-type]
            str(exe),
            *args,
            env=dict(os.environ),
            cwd=str(cwd),
        ) as (conn, proc):
            await conn.initialize(protocol_version=1)
            sess = await conn.new_session(cwd=str(cwd), mcp_servers=list(mcp_servers))

            async def _kill_proc() -> None:
                if proc.returncode is None:
                    proc.terminate()

            return await _drive_prompt(
                conn=conn,
                acp_session_id=sess.session_id,
                prompt=prompt,
                handler=handler,
                cancel_ev=cancel_ev,
                timeout_s=timeout_s,
                role=role,
                on_abort=_kill_proc,
            )
    except Exception as exc:
        logger.exception("ACP execution failed (%s)", app_data_dir)
        return AgentTaskResult(
            agent_id="antigravity-acp",
            role=role,
            content="",
            files_modified=tuple(handler.files_modified),
            success=False,
            error=str(exc),
        )
