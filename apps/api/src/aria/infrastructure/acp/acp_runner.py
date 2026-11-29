"""Low-level `agy acp` stdio process spawner for AntigravityACPAdapter."""

import asyncio
import logging
import os
import shutil
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path

from acp import Client, spawn_agent_process
from acp.schema import McpServerStdio, TextContentBlock

from aria.domain.entities import AgentRole, AgentTaskResult
from aria.domain.events import DomainEvent
from aria.domain.ports import ApprovalCallback
from aria.infrastructure.acp.acp_client_handler import BridgeACPClient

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
) -> AgentTaskResult:
    handler = BridgeACPClient(mission_id, role, cwd, on_event, on_permission)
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
            prompt_task = asyncio.create_task(
                conn.prompt(session_id=sess.session_id, prompt=[TextContentBlock(type="text", text=prompt)])
            )
            cancel_task = asyncio.create_task(cancel_ev.wait())
            done, pending = await asyncio.wait(
                {prompt_task, cancel_task}, timeout=timeout_s, return_when=asyncio.FIRST_COMPLETED
            )
            for p in pending:
                p.cancel()
            if cancel_task in done or prompt_task not in done:
                if proc.returncode is None:
                    proc.terminate()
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
            await handler.flush_buffers(sess.session_id)
            await handler.finalize_open_calls()
        return AgentTaskResult(
            agent_id="antigravity-acp",
            role=role,
            content="".join(handler.collected_chunks).strip() or "Completed via agy acp.",
            files_modified=tuple(handler.files_modified),
            success=True,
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
