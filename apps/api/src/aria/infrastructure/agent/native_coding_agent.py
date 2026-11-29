"""Native $0 ReAct Tool-Calling Coding Agent implementing AgentGatewayPort."""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path

from aria.domain.agent_tools import LLMMessage, ToolResult
from aria.domain.entities import AgentCapabilities, AgentRole, AgentTaskResult
from aria.domain.events import DomainEvent, EventKind
from aria.domain.ports import ApprovalCallback, MCPPort, ToolLLMRouterPort
from aria.infrastructure.config.settings import Settings
from aria.infrastructure.tools.tool_registry import ToolBelt

_ROLE_PROMPTS: dict[AgentRole, str] = {
    AgentRole.IMPLEMENTER: (
        "You are A.R.I.A. Native Implementer operating inside an isolated Git worktree. "
        "Inspect code with read_file/grep_search/glob_files before editing. "
        "Apply surgical edits with edit_file, test with run_command, and call delegate_subagent when helpful."
    ),
    AgentRole.ANDROID_SPECIALIST: (
        "You are A.R.I.A. Android/KMP Specialist. Use android_describe, android_docs, android_studio, "
        "android_run, android_ui_inspect, and adb_logcat alongside surgical file tools. Verify builds."
    ),
    AgentRole.RESEARCHER: (
        "You are A.R.I.A. Codebase Explorer (read-only). Return exact file paths, symbols & facts."
    ),
    AgentRole.CODE_REVIEWER: (
        "You are A.R.I.A. Code Reviewer (read-only). Identify bugs, regressions & missing tests."
    ),
    AgentRole.SECURITY_REVIEWER: (
        "You are A.R.I.A. Security Reviewer (read-only). Audit secrets, injections & auth."
    ),
    AgentRole.TEST_ENGINEER: (
        "You are A.R.I.A. Test Engineer. Write focused unit/integration tests and verify pass."
    ),
}


class NativeCodingAgent:
    """Self-sufficient ReAct coding & Android agent powered by $0 tool-calling LLMs."""

    def __init__(
        self,
        settings: Settings,
        llm_router: ToolLLMRouterPort,
        mcp_registry: MCPPort | None = None,
    ) -> None:
        self._settings = settings
        self._llm = llm_router
        self._mcp = mcp_registry
        self._sessions: dict[str, Path] = {}
        self._cancel_flags: dict[str, asyncio.Event] = {}

    async def discover(self) -> AgentCapabilities:
        return AgentCapabilities(
            agent_id="aria-native-zero-cost",
            display_name="A.R.I.A. Native $0 ReAct Engine",
            protocol="ReAct-Tools/1.0",
            roles=(
                AgentRole.IMPLEMENTER,
                AgentRole.ANDROID_SPECIALIST,
                AgentRole.DEBUGGER,
                AgentRole.RESEARCHER,
                AgentRole.TEST_ENGINEER,
                AgentRole.CODE_REVIEWER,
                AgentRole.SECURITY_REVIEWER,
            ),
            available=True,
            notes="Tool-calling coding agent with Android CLI/Studio, MCP & Subagents",
        )

    async def start_session(self, cwd: Path, role: AgentRole) -> str:
        sid = f"nat-{role.value}-{uuid.uuid4().hex[:8]}"
        self._sessions[sid] = cwd
        self._cancel_flags[sid] = asyncio.Event()
        return sid

    async def _run_react_loop(
        self,
        *,
        cwd: Path,
        prompt: str,
        role: AgentRole,
        on_event: Callable[[DomainEvent], Awaitable[None]],
        on_permission: ApprovalCallback,
        mission_id: str,
        cancel_ev: asyncio.Event,
        max_steps: int,
        allow_subagents: bool,
        shared_modified: list[str],
    ) -> AgentTaskResult:
        async def _run_subagent(sub_role: AgentRole, sub_prompt: str) -> str:
            res = await self._run_react_loop(
                cwd=cwd,
                prompt=sub_prompt,
                role=sub_role,
                on_event=on_event,
                on_permission=on_permission,
                mission_id=mission_id,
                cancel_ev=cancel_ev,
                max_steps=6,
                allow_subagents=False,
                shared_modified=shared_modified,
            )
            return res.content or (res.error or "No findings.")

        belt = ToolBelt(
            cwd=cwd,
            role=role,
            mission_id=mission_id,
            on_event=on_event,
            on_permission=on_permission,
            mcp_registry=self._mcp,
            subagent_runner=_run_subagent if allow_subagents else None,
        )
        sys_msg = _ROLE_PROMPTS.get(role, _ROLE_PROMPTS[AgentRole.IMPLEMENTER])
        messages: list[LLMMessage] = [
            LLMMessage(role="system", content=sys_msg),
            LLMMessage(role="user", content=prompt),
        ]
        total_in = 0
        total_out = 0
        last_text = ""

        for step in range(max_steps):
            if cancel_ev.is_set():
                return AgentTaskResult(
                    agent_id="aria-native-zero-cost", role=role, content=last_text,
                    files_modified=tuple(shared_modified), success=False, error="Cancelled by user",
                )
            resp = await self._llm.complete_with_tools(messages, belt.specs(), role)
            total_in += resp.tokens_in
            total_out += resp.tokens_out
            if resp.content:
                last_text = resp.content
                await on_event(
                    DomainEvent(
                        mission_id=mission_id,
                        kind=EventKind.THOUGHT_DELTA if resp.tool_calls else EventKind.MESSAGE_DELTA,
                        agent_role=role.value,
                        payload={"text": resp.content, "step": step + 1, "model": resp.model},
                    )
                )
            if not resp.tool_calls:
                for p in belt.files_modified:
                    if p not in shared_modified:
                        shared_modified.append(p)
                return AgentTaskResult(
                    agent_id="aria-native-zero-cost",
                    role=role,
                    content=last_text or "Completed via Native $0 ReAct Engine.",
                    files_modified=tuple(shared_modified),
                    success=True,
                    tokens_in=total_in,
                    tokens_out=total_out,
                )

            messages.append(LLMMessage(role="assistant", content=resp.content, tool_calls=resp.tool_calls))
            all_ro = all(belt.is_read_only(tc.name) for tc in resp.tool_calls)
            results: list[ToolResult] = (
                list(await asyncio.gather(*(belt.execute(tc) for tc in resp.tool_calls)))
                if all_ro and len(resp.tool_calls) > 1
                else [await belt.execute(tc) for tc in resp.tool_calls]
            )
            for tr in results:
                messages.append(
                    LLMMessage(role="tool", content=tr.output, tool_call_id=tr.call_id, name=tr.name)
                )

        for p in belt.files_modified:
            if p not in shared_modified:
                shared_modified.append(p)
        return AgentTaskResult(
            agent_id="aria-native-zero-cost",
            role=role,
            content=last_text or f"Reached max tool steps ({max_steps}).",
            files_modified=tuple(shared_modified),
            success=bool(last_text or shared_modified),
            tokens_in=total_in,
            tokens_out=total_out,
        )

    async def run_task(
        self,
        session_id: str,
        prompt: str,
        role: AgentRole,
        on_event: Callable[[DomainEvent], Awaitable[None]],
        on_permission: ApprovalCallback,
        mission_id: str,
    ) -> AgentTaskResult:
        cwd = self._sessions.get(session_id, Path.cwd())
        cancel_ev = self._cancel_flags.setdefault(session_id, asyncio.Event())
        shared_modified: list[str] = []
        try:
            return await self._run_react_loop(
                cwd=cwd,
                prompt=prompt,
                role=role,
                on_event=on_event,
                on_permission=on_permission,
                mission_id=mission_id,
                cancel_ev=cancel_ev,
                max_steps=max(4, self._settings.native_agent_max_steps),
                allow_subagents=True,
                shared_modified=shared_modified,
            )
        except Exception as exc:
            return AgentTaskResult(
                agent_id="aria-native-zero-cost",
                role=role,
                content="",
                files_modified=tuple(shared_modified),
                success=False,
                error=str(exc),
            )

    async def cancel(self, session_id: str) -> None:
        if ev := self._cancel_flags.get(session_id):
            ev.set()

    async def close_session(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)
        self._cancel_flags.pop(session_id, None)
