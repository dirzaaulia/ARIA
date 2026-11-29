"""Unit tests for Native $0 Coding Agent ReAct loop, parallel tools, subagents & failover."""

from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from aria.application.context.context_engine import ContextEngine
from aria.application.orchestration.graph_state import MissionGraphState
from aria.application.orchestration.langgraph_engine import LangGraphOrchestrator
from aria.application.orchestration.strategies import OrchestrationStrategy
from aria.application.quality.quality_gate import QualityGateService
from aria.domain.agent_tools import LLMMessage, LLMToolResponse, ToolCall, ToolSpec
from aria.domain.entities import (
    AgentCapabilities,
    AgentRole,
    AgentTaskResult,
    ApprovalRequest,
    ApprovalStatus,
    FileDiffPair,
    MemoryEntry,
    QualityVerdict,
    WorktreeChangedFile,
    WorktreeSession,
)
from aria.domain.events import DomainEvent, EventKind
from aria.infrastructure.agent.native_coding_agent import NativeCodingAgent
from aria.infrastructure.config.settings import Settings


class _LocalMem:
    async def save_finding(
        self, workspace_id: str, title: str, content: str, tags: tuple[str, ...]
    ) -> MemoryEntry:
        return MemoryEntry("m", workspace_id, title, content, tags, True)

    async def hybrid_search(self, workspace_id: str, query: str, limit: int = 5) -> list[MemoryEntry]:
        return []


class _LocalWs:
    def create_worktree(self, mission_id: str, workspace_id: str, repo_root: Path) -> WorktreeSession:
        return WorktreeSession(mission_id, workspace_id, repo_root, repo_root, "main", "HEAD")

    def ensure_worktree(self, key_id: str, workspace_id: str, repo_root: Path) -> WorktreeSession:
        return WorktreeSession(key_id, workspace_id, repo_root, repo_root, "main", "HEAD")

    def list_changed_files(self, worktree_path: Path) -> list[WorktreeChangedFile]:
        return []

    def get_diff_pair(self, worktree_path: Path, file_path: str) -> FileDiffPair:
        return FileDiffPair(file_path, "", "")

    def merge_worktree(self, session: WorktreeSession, commit_message: str) -> dict[str, Any]:
        return {"merged": True}

    def discard_worktree(self, session: WorktreeSession) -> None:
        return None


class _LocalApprovals:
    async def get_approval(self, approval_id: str) -> ApprovalRequest | None:
        return None

    async def create_approval(self, req: ApprovalRequest) -> ApprovalRequest:
        return req

    async def resolve_approval(
        self, approval_id: str, status: ApprovalStatus, note: str = ""
    ) -> ApprovalRequest | None:
        return None

    async def list_pending(self, mission_id: str | None = None) -> list[ApprovalRequest]:
        return []


class _LocalBus:
    def __init__(self) -> None:
        self.events: list[DomainEvent] = []

    async def publish(self, event: DomainEvent) -> None:
        self.events.append(event)


class _LocalTelemetry:
    async def record_span(
        self, mission_id: str, name: str, attributes: dict[str, Any], duration_ms: float, status: str = "ok"
    ) -> None:
        return None

    async def list_spans(self, mission_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        return []


class _ScriptedToolRouter:
    def __init__(self, script: list[LLMToolResponse]) -> None:
        self._script = list(script)
        self.calls: list[list[LLMMessage]] = []

    async def complete(self, system: str, prompt: str, role: AgentRole) -> dict[str, Any]:
        return {"provider": "fake", "model": "fake-0", "content": "1. Read\n2. Edit"}

    def provider_status(self) -> list[dict[str, Any]]:
        return []

    async def complete_with_tools(
        self, messages: list[LLMMessage], tools: list[ToolSpec], role: AgentRole, on_delta: Any = None
    ) -> LLMToolResponse:
        self.calls.append(list(messages))
        resp = self._script.pop(0)
        if on_delta is not None and resp.content:
            await on_delta(resp.content)
        return resp


@pytest.mark.asyncio
async def test_native_agent_react_loop_parallel_reads_and_worktree_jail(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("VALUE = 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("OTHER = 2\n", encoding="utf-8")

    router = _ScriptedToolRouter(
        [
            LLMToolResponse(
                "groq",
                "gpt-oss",
                "Inspecting files",
                tool_calls=(
                    ToolCall("c1", "read_file", {"path": "a.py"}),
                    ToolCall("c2", "read_file", {"path": "../../outside.txt"}),
                ),
            ),
            LLMToolResponse(
                "groq",
                "gpt-oss",
                "Delegating research",
                tool_calls=(
                    ToolCall(
                        "c3", "delegate_subagent", {"role": "researcher", "prompt": "Check b.py"}
                    ),
                ),
            ),
            LLMToolResponse("groq", "gpt-oss", "Found OTHER = 2 in b.py"),
            LLMToolResponse(
                "groq",
                "gpt-oss",
                "Applying edit",
                tool_calls=(
                    ToolCall(
                        "c4",
                        "edit_file",
                        {"path": "a.py", "target": "VALUE = 1", "replacement": "VALUE = 42"},
                    ),
                ),
            ),
            LLMToolResponse("groq", "gpt-oss", "Updated a.py VALUE to 42."),
        ]
    )
    agent = NativeCodingAgent(Settings(native_agent_max_steps=8), router)
    sid = await agent.start_session(tmp_path, AgentRole.IMPLEMENTER)
    events: list[DomainEvent] = []

    async def _ev(ev: DomainEvent) -> None:
        events.append(ev)

    async def _perm(_req: Any) -> bool:
        return True

    res = await agent.run_task(sid, "Update VALUE in a.py", AgentRole.IMPLEMENTER, _ev, _perm, "msn-nat-1")
    assert res.success is True
    assert "a.py" in res.files_modified
    assert "VALUE = 42" in (tmp_path / "a.py").read_text(encoding="utf-8")
    assert "PermissionError" in router.calls[1][-1].content
    assert any(e.kind == EventKind.TOOL_INVOKED for e in events)


class _PassVerifier:
    async def verify_workspace(self, worktree_path: Path, stack_hint: str = "") -> QualityVerdict:
        return QualityVerdict(True, ("pytest",), "passed")


class _NoAcp:
    async def discover(self) -> AgentCapabilities:
        return AgentCapabilities("acp", "ACP", "acp", (), available=False)

    async def start_session(self, cwd: Path, role: AgentRole) -> str:
        return "s0"

    async def run_task(self, *args: Any, **kwargs: Any) -> AgentTaskResult:
        return AgentTaskResult("acp", AgentRole.IMPLEMENTER, "", success=False)

    async def cancel(self, session_id: str) -> None:
        return None

    async def close_session(self, session_id: str) -> None:
        return None


class _StubNativeAgent:
    async def discover(self) -> AgentCapabilities:
        return AgentCapabilities("aria-native-zero-cost", "Native", "ReAct", (AgentRole.IMPLEMENTER,), True)

    async def start_session(self, cwd: Path, role: AgentRole) -> str:
        return "nat-1"

    async def run_task(self, *args: Any, **kwargs: Any) -> AgentTaskResult:
        return AgentTaskResult(
            "aria-native-zero-cost", AgentRole.IMPLEMENTER, "Native succeeded", ("ok.py",), True
        )

    async def cancel(self, session_id: str) -> None:
        return None

    async def close_session(self, session_id: str) -> None:
        return None


@pytest.mark.asyncio
async def test_langgraph_hybrid_acp_to_native_failover(tmp_path: Path) -> None:
    mem, bus, llm = _LocalMem(), _LocalBus(), _ScriptedToolRouter([])
    orch = LangGraphOrchestrator(
        checkpointer=InMemorySaver(),
        context_engine=ContextEngine(mem),
        strategy=OrchestrationStrategy(llm),
        agent_gateway=_NoAcp(),
        native_agent=_StubNativeAgent(),
        llm_router=llm,
        quality_gate=QualityGateService(_PassVerifier(), _LocalWs(), llm),
        approvals=_LocalApprovals(),
        event_bus=bus,
        telemetry=_LocalTelemetry(),
        memory=mem,
    )
    state: MissionGraphState = {
        "mission_id": "msn-hybrid-1",
        "workspace_id": "ws-1",
        "worktree_path": str(tmp_path),
        "objective": "Fix bug in module",
        "mode": "team",
        "engine": "auto",
        "conversation_history": "",
        "plan_steps": [],
        "context_text": "",
        "agent_output": "",
        "files_modified": [],
        "quality_passed": True,
        "quality_summary": "",
        "approved": True,
        "retry_count": 0,
        "max_retries": 1,
        "verify_feedback": "",
        "review_notes": "",
        "execution_applied": False,
    }
    out, interrupted = await orch.run(state)
    assert interrupted is False
    assert out["execution_applied"] is True
    assert out["engine_used"] == "native"
    assert out["agent_output"] == "Native succeeded"
