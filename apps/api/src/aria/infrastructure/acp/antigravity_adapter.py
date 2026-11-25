"""Official Antigravity CLI (`agy acp`) adapter via `agent-client-protocol` SDK."""

import asyncio
import logging
import os
import shutil
import sys
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, cast

from acp import Client, spawn_agent_process
from acp.schema import (
    AgentMessageChunk,
    AgentThoughtChunk,
    AllowedOutcome,
    PermissionOption,
    ReadTextFileResponse,
    RequestPermissionResponse,
    TextContentBlock,
    ToolCallProgress,
    ToolCallStart,
    ToolCallUpdate,
    WriteTextFileResponse,
)

from aria.domain.entities import (
    AgentCapabilities,
    AgentRole,
    AgentTaskResult,
    ApprovalRequest,
)
from aria.domain.events import DomainEvent, EventKind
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
        for candidate in (Path.home() / ".local" / "bin" / "agy", Path("/usr/local/bin/agy")):
            if candidate.exists():
                return candidate
    return None


class _BridgeACPClient:
    """Handles ACP client callbacks (`session_update`, permissions, worktree-scoped I/O)."""

    def __init__(
        self,
        mission_id: str,
        role: AgentRole,
        cwd: Path,
        on_event: Callable[[DomainEvent], Awaitable[None]],
        on_permission: Callable[[ApprovalRequest], Awaitable[bool]],
    ) -> None:
        self._mission_id = mission_id
        self._role = role
        self._cwd = cwd.resolve()
        self._on_event = on_event
        self._on_permission = on_permission
        self.collected_chunks: list[str] = []
        self.files_modified: list[str] = []

    async def session_update(self, session_id: str, update: Any, **kwargs: Any) -> None:
        if isinstance(update, AgentThoughtChunk):
            txt = getattr(update.content, "text", "") if update.content else ""
            if txt:
                await self._on_event(
                    DomainEvent(
                        mission_id=self._mission_id,
                        kind=EventKind.THOUGHT_DELTA,
                        agent_role=self._role.value,
                        payload={"text": txt, "session_id": session_id},
                    )
                )
        elif isinstance(update, AgentMessageChunk):
            txt = getattr(update.content, "text", "") if update.content else ""
            if txt:
                self.collected_chunks.append(txt)
        elif isinstance(update, ToolCallStart):
            await self._on_event(
                DomainEvent(
                    mission_id=self._mission_id,
                    kind=EventKind.TOOL_INVOKED,
                    agent_role=self._role.value,
                    payload={"tool": update.title or update.kind or "tool", "call_id": update.tool_call_id},
                )
            )
        elif isinstance(update, ToolCallProgress):
            for loc in getattr(update, "locations", None) or []:
                p = getattr(loc, "path", None)
                if p and p not in self.files_modified:
                    self.files_modified.append(str(p))
            if update.status in ("completed", "failed"):
                await self._on_event(
                    DomainEvent(
                        mission_id=self._mission_id,
                        kind=EventKind.TOOL_OBSERVED,
                        agent_role=self._role.value,
                        payload={"call_id": update.tool_call_id, "status": update.status},
                    )
                )

    async def request_permission(
        self,
        session_id: str,
        tool_call: ToolCallUpdate,
        options: list[PermissionOption],
        **kwargs: Any,
    ) -> RequestPermissionResponse:
        req = ApprovalRequest(
            id=uuid.uuid4().hex[:12],
            mission_id=self._mission_id,
            action_type="acp_tool_permission",
            title=getattr(tool_call, "title", None) or "ACP Tool Permission",
            details={"session_id": session_id, "tool_call_id": tool_call.tool_call_id},
            risk_level="high",
        )
        approved = await self._on_permission(req)
        allow_opt = next((o.option_id for o in options if "allow" in o.kind.lower()), options[0].option_id)
        reject_opt = next((o.option_id for o in options if "reject" in o.kind.lower()), options[-1].option_id)
        chosen = allow_opt if approved else reject_opt
        return RequestPermissionResponse(outcome=AllowedOutcome(outcome="selected", option_id=chosen))

    async def read_text_file(self, path: str, session_id: str, **kwargs: Any) -> ReadTextFileResponse:
        target = (self._cwd / path).resolve()
        if not str(target).startswith(str(self._cwd)) or not target.is_file():
            return ReadTextFileResponse(content="")
        return ReadTextFileResponse(content=target.read_text(encoding="utf-8", errors="ignore"))

    async def write_text_file(
        self, content: str, path: str, session_id: str, **kwargs: Any
    ) -> WriteTextFileResponse:
        target = (self._cwd / path).resolve()
        if not str(target).startswith(str(self._cwd)):
            raise PermissionError("Write outside isolated worktree is forbidden")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        if path not in self.files_modified:
            self.files_modified.append(path)
        return WriteTextFileResponse()

    def on_connect(self, conn: Any) -> None:
        return None


class AntigravityACPAdapter:
    """Implements AgentGatewayPort using official `agy acp` via JSON-RPC stdio."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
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

        handler = _BridgeACPClient(mission_id, role, cwd, on_event, on_permission)
        args = ["acp", "--stdio", f"--app-data-dir={self._settings.agy_app_data_dir}"]
        try:
            async with spawn_agent_process(
                lambda _conn: cast(Client, handler),
                str(exe),
                *args,
                env=dict(os.environ),
                cwd=str(cwd),
            ) as (conn, _proc):
                await conn.initialize(protocol_version=1)
                sess = await conn.new_session(cwd=str(cwd), mcp_servers=[])
                await conn.prompt(
                    session_id=sess.session_id,
                    prompt=[TextContentBlock(type="text", text=prompt)],
                )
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
