"""ACP Client callback handler (`session_update`, permissions, worktree-scoped I/O)."""

import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from acp.schema import (
    AgentMessageChunk,
    AgentThoughtChunk,
    AllowedOutcome,
    PermissionOption,
    ReadTextFileResponse,
    RequestPermissionResponse,
    ToolCallProgress,
    ToolCallStart,
    ToolCallUpdate,
    WriteTextFileResponse,
)

from aria.domain.entities import AgentRole, ApprovalRequest
from aria.domain.events import DomainEvent, EventKind


class BridgeACPClient:
    """Receives ACP session updates and enforces worktree boundaries on client I/O."""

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
        self, session_id: str, tool_call: ToolCallUpdate, options: list[PermissionOption], **kwargs: Any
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
        return RequestPermissionResponse(
            outcome=AllowedOutcome(outcome="selected", option_id=allow_opt if approved else reject_opt)
        )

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
