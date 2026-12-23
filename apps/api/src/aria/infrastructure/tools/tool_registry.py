"""Unified ToolBelt registry assembling Worktree, Android CLI/Studio, MCP & Subagent tools."""

import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path

from aria.domain.agent_tools import ToolCall, ToolResult, ToolSpec
from aria.domain.dlp import redact_secrets
from aria.domain.entities import AgentRole, ApprovalRequest
from aria.domain.events import DomainEvent, EventKind
from aria.domain.ports import ApprovalCallback, MCPPort
from aria.infrastructure.tools.android_tools import ANDROID_TOOL_SPECS, execute_android_tool
from aria.infrastructure.tools.browser_tools import BROWSER_TOOL_SPECS, execute_browser_tool
from aria.infrastructure.tools.git_ast_tools import GIT_AST_TOOL_SPECS, execute_git_ast_tool
from aria.infrastructure.tools.web_tools import WEB_TOOL_SPECS, execute_web_tool
from aria.infrastructure.tools.workspace_tools import WORKSPACE_TOOL_SPECS, execute_workspace_tool

_READ_ONLY_ROLES = frozenset({AgentRole.RESEARCHER, AgentRole.CODE_REVIEWER, AgentRole.SECURITY_REVIEWER})
_ANDROID_NAMES = frozenset(s.name for s in ANDROID_TOOL_SPECS)
_BROWSER_NAMES = frozenset(s.name for s in BROWSER_TOOL_SPECS)
_WORKSPACE_NAMES = frozenset(s.name for s in WORKSPACE_TOOL_SPECS)
_GIT_AST_NAMES = frozenset(s.name for s in GIT_AST_TOOL_SPECS)
_WEB_NAMES = frozenset(s.name for s in WEB_TOOL_SPECS)

_MCP_LIST_SPEC = ToolSpec(
    name="mcp_list_tools",
    description="List configured MCP servers or inspect tools exported by a named MCP server.",
    parameters={"type": "object", "properties": {"server_name": {"type": "string", "default": ""}}},
    read_only=True,
)
_MCP_CALL_SPEC = ToolSpec(
    name="mcp_call_tool",
    description="Invoke a tool exported by a configured stdio MCP server.",
    parameters={
        "type": "object",
        "properties": {
            "server_name": {"type": "string"},
            "tool_name": {"type": "string"},
            "arguments": {"type": "object", "default": {}},
        },
        "required": ["server_name", "tool_name"],
    },
    read_only=False,
)
_SUBAGENT_SPEC = ToolSpec(
    name="delegate_subagent",
    description="Delegate focused exploration, review, security audit, or test authoring to a child agent.",
    parameters={
        "type": "object",
        "properties": {
            "role": {
                "type": "string",
                "enum": ["researcher", "code_reviewer", "security_reviewer", "test_engineer"],
            },
            "prompt": {"type": "string"},
        },
        "required": ["role", "prompt"],
    },
    read_only=False,
)
_ASK_USER_SPEC = ToolSpec(
    name="ask_user",
    description=(
        "Pause and ask the user for clarification/confirmation when required data is missing, "
        "mismatched, or infeasible. Never fabricate or mock missing data."
    ),
    parameters={
        "type": "object",
        "properties": {
            "question": {"type": "string"},
            "reason": {"type": "string"},
            "options": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["question"],
    },
    read_only=False,
)


def _summarize_tool_args(args: dict[str, object]) -> str:
    for k in ("path", "command", "pattern", "query", "url", "symbol", "tool_name", "server_name", "action"):
        val = args.get(k)
        if isinstance(val, str) and val.strip():
            return redact_secrets(val.strip().splitlines()[0])[:110]
    if isinstance(paths := args.get("paths"), list) and paths:
        return redact_secrets(", ".join(str(p) for p in paths[:3]))[:110]
    return ""


class ToolBelt:
    """Role-scoped, worktree-jailed execution belt for NativeCodingAgent."""

    def __init__(
        self,
        cwd: Path,
        role: AgentRole,
        mission_id: str,
        on_event: Callable[[DomainEvent], Awaitable[None]],
        on_permission: ApprovalCallback,
        mcp_registry: MCPPort | None = None,
        subagent_runner: Callable[[AgentRole, str], Awaitable[str]] | None = None,
        allow_web_tools: bool = True,
    ) -> None:
        self._cwd = cwd
        self._role = role
        self._mission_id = mission_id
        self._on_event = on_event
        self._on_permission = on_permission
        self._mcp = mcp_registry
        self._subagent = subagent_runner
        self._allow_web = allow_web_tools
        self.files_modified: list[str] = []

    def specs(self) -> list[ToolSpec]:
        ro_only = self._role in _READ_ONLY_ROLES
        web = (*WEB_TOOL_SPECS, *BROWSER_TOOL_SPECS) if self._allow_web else ()
        all_base = (*WORKSPACE_TOOL_SPECS, *GIT_AST_TOOL_SPECS, *ANDROID_TOOL_SPECS, *web)
        base = [s for s in all_base if not ro_only or s.read_only]
        if self._mcp is not None:
            base.append(_MCP_LIST_SPEC)
            if not ro_only:
                base.append(_MCP_CALL_SPEC)
        if not ro_only:
            base.append(_ASK_USER_SPEC)
            if self._subagent is not None:
                base.append(_SUBAGENT_SPEC)
        return base

    def is_read_only(self, name: str) -> bool:
        return next((s.read_only for s in self.specs() if s.name == name), False)

    async def execute(self, call: ToolCall) -> ToolResult:
        cid = call.id or f"tc-{uuid.uuid4().hex[:8]}"
        detail = _summarize_tool_args(call.arguments)
        payload: dict[str, object] = {"tool": call.name, "call_id": cid}
        if detail:
            payload["detail"] = detail
        await self._on_event(
            DomainEvent(
                mission_id=self._mission_id,
                kind=EventKind.TOOL_INVOKED,
                agent_role=self._role.value,
                payload=payload,
            )
        )
        is_err = False
        try:
            allowed = {s.name for s in self.specs()}
            if call.name not in allowed:
                raise PermissionError(f"Tool '{call.name}' is not permitted for role {self._role.value}")
            if call.name in _WORKSPACE_NAMES:
                out = await execute_workspace_tool(
                    call.name,
                    call.arguments,
                    self._cwd,
                    self._mission_id,
                    self._on_permission,
                    self.files_modified,
                )
            elif call.name in _GIT_AST_NAMES:
                out = await execute_git_ast_tool(call.name, call.arguments, self._cwd)
            elif call.name in _ANDROID_NAMES:
                out = await execute_android_tool(
                    call.name, call.arguments, self._cwd, self._mission_id, self._on_permission
                )
            elif call.name in _WEB_NAMES and self._allow_web:
                out = await execute_web_tool(call.name, call.arguments)
            elif call.name in _BROWSER_NAMES and self._allow_web:
                out = await execute_browser_tool(call.name, call.arguments, self._cwd)
            elif call.name == "ask_user":
                q = str(call.arguments["question"])
                reason = str(call.arguments.get("reason", ""))
                approved = await self._on_permission(
                    ApprovalRequest(
                        id=uuid.uuid4().hex[:12],
                        mission_id=self._mission_id,
                        action_type="ask_user",
                        title=q[:80],
                        details={
                            "question": q,
                            "reason": reason,
                            "options": call.arguments.get("options", []),
                        },
                    )
                )
                out = (
                    f"User confirmed clarification for: {q}"
                    if approved
                    else f"User declined or cancelled request: {q}. Stop and await updated instructions."
                )
            elif call.name == "mcp_list_tools" and self._mcp is not None:
                srv = str(call.arguments.get("server_name", "")).strip()
                res = await self._mcp.list_server_tools(srv) if srv else await self._mcp.list_servers()
                out = str(res)
            elif call.name == "mcp_call_tool" and self._mcp is not None:
                res = await self._mcp.call_server_tool(
                    str(call.arguments["server_name"]),
                    str(call.arguments["tool_name"]),
                    dict(call.arguments.get("arguments") or {}),
                )
                out = str(res)
            elif call.name == "delegate_subagent" and self._subagent is not None:
                sub_role = AgentRole(str(call.arguments.get("role", "researcher")))
                out = await self._subagent(sub_role, str(call.arguments["prompt"]))
            else:
                raise ValueError(f"Unhandled tool: {call.name}")
        except Exception as exc:
            is_err = True
            out = f"Error ({type(exc).__name__}): {exc}"

        preview = redact_secrets(out.strip().replace("\n", " "))[:140]
        await self._on_event(
            DomainEvent(
                mission_id=self._mission_id,
                kind=EventKind.TOOL_OBSERVED,
                agent_role=self._role.value,
                payload={
                    "call_id": cid,
                    "status": "failed" if is_err else "completed",
                    "output_preview": preview,
                },
            )
        )
        for line in out.splitlines():
            if line.startswith("ARTIFACT_FILE:") and (fname := line.split(":", 1)[1].strip()):
                kind = "compose_preview" if "studio" in call.name else "android_screenshot"
                await self._on_event(
                    DomainEvent(
                        mission_id=self._mission_id,
                        kind=EventKind.ARTIFACT_READY,
                        agent_role=self._role.value,
                        payload={"filename": fname, "tool": call.name, "kind": kind},
                    )
                )
        clipped = out if len(out) <= 8000 else out[:8000] + "\n...[truncated]"
        return ToolResult(call_id=cid, name=call.name, output=clipped, is_error=is_err)
