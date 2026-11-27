"""Official Antigravity CLI (`agy acp`) adapter via `agent-client-protocol` SDK."""

import asyncio
import logging
import os
import shutil
import sys
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import cast

from acp import Client, spawn_agent_process
from acp.schema import McpServerStdio, TextContentBlock

from aria.domain.entities import AgentCapabilities, AgentRole, AgentTaskResult, ApprovalRequest
from aria.domain.events import DomainEvent
from aria.domain.ports import MCPPort
from aria.infrastructure.acp.acp_client_handler import BridgeACPClient
from aria.infrastructure.config.settings import Settings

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


class AntigravityACPAdapter:
    """Implements AgentGatewayPort using official `agy acp` via JSON-RPC stdio."""

    def __init__(self, settings: Settings, mcp_registry: MCPPort | None = None) -> None:
        self._settings = settings
        self._mcp = mcp_registry
        self._sessions: dict[str, Path] = {}
        self._cancel_flags: dict[str, asyncio.Event] = {}

    async def discover(self) -> AgentCapabilities:
        exe = resolve_agy_binary(self._settings.agy_binary)
        return AgentCapabilities(
            agent_id="antigravity-acp",
            display_name="Antigravity CLI (agy acp)",
            protocol="ACP/1.0",
            roles=(
                AgentRole.IMPLEMENTER,
                AgentRole.DEBUGGER,
                AgentRole.RESEARCHER,
                AgentRole.ANDROID_SPECIALIST,
                AgentRole.TEST_ENGINEER,
            ),
            available=exe is not None,
            notes=f"Binary: {exe}" if exe else "Install agy CLI to enable",
        )

    async def start_session(self, cwd: Path, role: AgentRole) -> str:
        sid = f"acp-{role.value}-{uuid.uuid4().hex[:8]}"
        self._sessions[sid] = cwd
        self._cancel_flags[sid] = asyncio.Event()
        return sid

    async def _build_mcp_servers(self) -> list[McpServerStdio]:
        if self._mcp is None:
            return []
        servers = await self._mcp.list_servers()
        return [
            McpServerStdio(
                name=str(s["name"]),
                command=str(s["command"]),
                args=[str(a) for a in s.get("args", [])],
                env=[],
            )
            for s in servers
            if s.get("enabled", True)
        ]

    async def run_task(
        self,
        session_id: str,
        prompt: str,
        role: AgentRole,
        on_event: Callable[[DomainEvent], Awaitable[None]],
        on_permission: Callable[[ApprovalRequest], Awaitable[bool]],
        mission_id: str,
    ) -> AgentTaskResult:
        exe = resolve_agy_binary(self._settings.agy_binary)
        cwd = self._sessions.get(session_id, Path.cwd())
        if exe is None:
            return AgentTaskResult(
                agent_id="antigravity-acp",
                role=role,
                content="",
                success=False,
                error="Official `agy` CLI not found on PATH.",
            )

        cancel_ev = self._cancel_flags.setdefault(session_id, asyncio.Event())
        handler = BridgeACPClient(mission_id, role, cwd, on_event, on_permission)
        args = ["acp", "--stdio", f"--app-data-dir={self._settings.agy_app_data_dir}"]
        mcp_servers = await self._build_mcp_servers()
        try:
            async with spawn_agent_process(
                lambda _conn: cast(Client, handler),
                str(exe),
                *args,
                env=dict(os.environ),
                cwd=str(cwd),
            ) as (conn, proc):
                await conn.initialize(protocol_version=1)
                sess = await conn.new_session(cwd=str(cwd), mcp_servers=list(mcp_servers))
                prompt_task = asyncio.create_task(
                    conn.prompt(
                        session_id=sess.session_id,
                        prompt=[TextContentBlock(type="text", text=prompt)],
                    )
                )
                cancel_task = asyncio.create_task(cancel_ev.wait())
                done, pending = await asyncio.wait(
                    {prompt_task, cancel_task},
                    timeout=self._settings.acp_task_timeout_s,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for p in pending:
                    p.cancel()
                if cancel_task in done or prompt_task not in done:
                    if proc.returncode is None:
                        proc.terminate()
                    reason = "Cancelled by user" if cancel_ev.is_set() else "ACP task timed out"
                    return AgentTaskResult(
                        agent_id="antigravity-acp", role=role, content="", success=False, error=reason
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
            logger.exception("ACP execution failed")
            return AgentTaskResult(
                agent_id="antigravity-acp", role=role, content="", success=False, error=str(exc)
            )

    async def cancel(self, session_id: str) -> None:
        if ev := self._cancel_flags.get(session_id):
            ev.set()

    async def close_session(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)
        self._cancel_flags.pop(session_id, None)
