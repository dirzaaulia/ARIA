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
from aria.domain.policies import SafetyPolicyEngine


def _extract_command_and_path(meta: dict[str, Any]) -> tuple[str | None, str | None]:
    raw_input = meta.get("raw_input")
    cmd: str | None = None
    fpath: str | None = None
    if isinstance(raw_input, dict):
        for key in ("command", "cmd", "CommandLine", "script"):
            val = raw_input.get(key)
            if isinstance(val, str) and val.strip():
                cmd = val.strip()
                break
        for key in ("path", "file_path", "TargetFile", "file"):
            val = raw_input.get(key)
            if isinstance(val, str) and val.strip():
                fpath = val.strip()
                break
    elif isinstance(raw_input, str) and raw_input.strip():
        cmd = raw_input.strip()
    locations = meta.get("locations") or []
    if not fpath and isinstance(locations, list) and locations:
        first = locations[0]
        fpath = getattr(first, "path", None) or (first.get("path") if isinstance(first, dict) else None)
    return cmd, fpath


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
        self._tool_calls: dict[str, dict[str, Any]] = {}
        self._open_calls: set[str] = set()
        self._thought_buf: list[str] = []
        self._msg_buf: list[str] = []
        self.collected_chunks: list[str] = []
        self.files_modified: list[str] = []

    async def flush_buffers(self, session_id: str = "") -> None:
        if self._thought_buf:
            text = "".join(self._thought_buf)
            self._thought_buf.clear()
            await self._on_event(
                DomainEvent(
                    mission_id=self._mission_id,
                    kind=EventKind.THOUGHT_DELTA,
                    agent_role=self._role.value,
                    payload={"text": text, "session_id": session_id},
                )
            )
        if self._msg_buf:
            text = "".join(self._msg_buf)
            self._msg_buf.clear()
            await self._on_event(
                DomainEvent(
                    mission_id=self._mission_id,
                    kind=EventKind.MESSAGE_DELTA,
                    agent_role=self._role.value,
                    payload={"text": text, "session_id": session_id},
                )
            )

    def _merge_tool_meta(self, call_id: str, obj: Any) -> dict[str, Any]:
        entry = self._tool_calls.setdefault(call_id, {})
        for field in ("kind", "title", "name", "raw_input", "locations"):
            val = getattr(obj, field, None)
            if val is not None and val != "":
                entry[field] = val
        return entry

    async def session_update(self, session_id: str, update: Any, **kwargs: Any) -> None:
        if isinstance(update, AgentThoughtChunk):
            txt = getattr(update.content, "text", "") if update.content else ""
            if txt:
                self._thought_buf.append(txt)
                if len("".join(self._thought_buf)) >= 80 or "\n" in txt:
                    await self.flush_buffers(session_id)
        elif isinstance(update, AgentMessageChunk):
            txt = getattr(update.content, "text", "") if update.content else ""
            if txt:
                self.collected_chunks.append(txt)
                self._msg_buf.append(txt)
                if len("".join(self._msg_buf)) >= 40 or "\n" in txt:
                    await self.flush_buffers(session_id)
        elif isinstance(update, ToolCallStart):
            await self.flush_buffers(session_id)
            self._open_calls.add(update.tool_call_id)
            meta = self._merge_tool_meta(update.tool_call_id, update)
            await self._on_event(
                DomainEvent(
                    mission_id=self._mission_id,
                    kind=EventKind.TOOL_INVOKED,
                    agent_role=self._role.value,
                    payload={
                        "tool": meta.get("title") or meta.get("kind") or "tool",
                        "call_id": update.tool_call_id,
                    },
                )
            )
        elif isinstance(update, ToolCallProgress):
            self._merge_tool_meta(update.tool_call_id, update)
            for loc in getattr(update, "locations", None) or []:
                p = getattr(loc, "path", None)
                if p and p not in self.files_modified:
                    self.files_modified.append(str(p))
            if update.status in ("completed", "failed"):
                self._open_calls.discard(update.tool_call_id)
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
        meta = self._merge_tool_meta(tool_call.tool_call_id, tool_call)
        kind = str(meta.get("kind") or "")
        title = str(meta.get("title") or meta.get("name") or "")
        cmd, fpath = _extract_command_and_path(meta)
        decision = SafetyPolicyEngine.evaluate_acp_tool(
            kind=kind, title=title, command=cmd, file_path=fpath, workspace_root=str(self._cwd)
        )
        allow_opt = next((o.option_id for o in options if "allow" in o.kind.lower()), options[0].option_id)
        reject_opt = next((o.option_id for o in options if "reject" in o.kind.lower()), options[-1].option_id)

        if not decision.allowed:
            await self._on_event(
                DomainEvent(
                    mission_id=self._mission_id,
                    kind=EventKind.TOOL_OBSERVED,
                    agent_role=self._role.value,
                    payload={
                        "call_id": tool_call.tool_call_id,
                        "status": "denied",
                        "reason": decision.reason,
                    },
                )
            )
            return RequestPermissionResponse(outcome=AllowedOutcome(outcome="selected", option_id=reject_opt))

        if not decision.requires_approval:
            await self._on_event(
                DomainEvent(
                    mission_id=self._mission_id,
                    kind=EventKind.TOOL_OBSERVED,
                    agent_role=self._role.value,
                    payload={
                        "call_id": tool_call.tool_call_id,
                        "status": "auto_approved",
                        "reason": decision.reason,
                    },
                )
            )
            return RequestPermissionResponse(outcome=AllowedOutcome(outcome="selected", option_id=allow_opt))

        req = ApprovalRequest(
            id=uuid.uuid4().hex[:12],
            mission_id=self._mission_id,
            action_type="acp_tool_permission",
            title=title or cmd or "ACP Tool Permission",
            details={
                "session_id": session_id,
                "tool_call_id": tool_call.tool_call_id,
                "kind": kind,
                "command": cmd,
                "file_path": fpath,
                "reason": decision.reason,
            },
            risk_level=decision.risk_level,
        )
        approved = await self._on_permission(req)
        return RequestPermissionResponse(
            outcome=AllowedOutcome(outcome="selected", option_id=allow_opt if approved else reject_opt)
        )

    async def read_text_file(self, path: str, session_id: str, **kwargs: Any) -> ReadTextFileResponse:
        target = (self._cwd / path).resolve()
        if not target.is_relative_to(self._cwd) or not target.is_file():
            return ReadTextFileResponse(content="")
        return ReadTextFileResponse(content=target.read_text(encoding="utf-8", errors="ignore"))

    async def write_text_file(
        self, content: str, path: str, session_id: str, **kwargs: Any
    ) -> WriteTextFileResponse:
        target = (self._cwd / path).resolve()
        if not target.is_relative_to(self._cwd):
            raise PermissionError("Write outside isolated worktree is forbidden")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        if path not in self.files_modified:
            self.files_modified.append(path)
        return WriteTextFileResponse()

    def on_connect(self, conn: Any) -> None:
        return None

    async def finalize_open_calls(self) -> None:
        for call_id in list(self._open_calls):
            self._open_calls.discard(call_id)
            await self._on_event(
                DomainEvent(
                    mission_id=self._mission_id,
                    kind=EventKind.TOOL_OBSERVED,
                    agent_role=self._role.value,
                    payload={"call_id": call_id, "status": "completed"},
                )
            )
