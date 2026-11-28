"""Unit tests for LangGraph self-healing verify->execute retry loop & review node."""

from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from aria.application.context.context_engine import ContextEngine
from aria.application.orchestration.graph_state import MissionGraphState
from aria.application.orchestration.langgraph_engine import LangGraphOrchestrator
from aria.application.orchestration.strategies import OrchestrationStrategy
from aria.application.quality.quality_gate import QualityGateService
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


class _FakeMem:
    async def save_finding(
        self, workspace_id: str, title: str, content: str, tags: tuple[str, ...]
    ) -> MemoryEntry:
        return MemoryEntry("m", workspace_id, title, content, tags, True)

    async def hybrid_search(self, workspace_id: str, query: str, limit: int = 5) -> list[MemoryEntry]:
        return []


class _FakeWs:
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


class _FakeApprovals:
    def __init__(self) -> None:
        self.items: dict[str, ApprovalRequest] = {}

    async def get_approval(self, approval_id: str) -> ApprovalRequest | None:
        return self.items.get(approval_id)

    async def create_approval(self, req: ApprovalRequest) -> ApprovalRequest:
        self.items[req.id] = req
        return req

    async def resolve_approval(
        self, approval_id: str, status: ApprovalStatus, note: str = ""
    ) -> ApprovalRequest | None:
        return self.items.get(approval_id)

    async def list_pending(self, mission_id: str | None = None) -> list[ApprovalRequest]:
        return []


class _FakeBus:
    def __init__(self) -> None:
        self.events: list[DomainEvent] = []

    async def publish(self, event: DomainEvent) -> None:
        self.events.append(event)


class _FakeTelemetry:
    async def record_span(
        self,
        mission_id: str,
        name: str,
        attributes: dict[str, Any],
        duration_ms: float,
        status: str = "ok",
    ) -> None:
        return None

    async def list_spans(self, mission_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        return []


class _FlakyVerifier:
    def __init__(self) -> None:
        self.calls = 0

    async def verify_workspace(self, worktree_path: Path, stack_hint: str = "") -> QualityVerdict:
        self.calls += 1
        if self.calls == 1:
            return QualityVerdict(False, ("pytest",), "1 failed: AssertionError")
        return QualityVerdict(True, ("pytest",), "all passed")


class _CountingLLM:
    def __init__(self) -> None:
        self.prompts: list[str] = []

    async def complete(self, system: str, prompt: str, role: AgentRole) -> dict[str, Any]:
        self.prompts.append(prompt)
        return {"provider": "fake", "model": "fake-0", "content": "Fixed", "tokens_in": 5, "tokens_out": 5}

    def provider_status(self) -> list[dict[str, Any]]:
        return []


class _AvailableAgent:
    def __init__(self) -> None:
        self.prompts: list[str] = []

    async def discover(self) -> AgentCapabilities:
        return AgentCapabilities("fake", "Fake", "acp", (), available=True)

    async def start_session(self, cwd: Path, role: AgentRole) -> str:
        return "s0"

    async def run_task(self, session_id: str, prompt: str, *args: Any, **kwargs: Any) -> AgentTaskResult:
        self.prompts.append(prompt)
        return AgentTaskResult(
            agent_id="fake",
            role=AgentRole.IMPLEMENTER,
            content="Fixed",
            files_modified=("app.py",),
            success=True,
        )

    async def cancel(self, session_id: str) -> None:
        return None

    async def close_session(self, session_id: str) -> None:
        return None


class _UnavailableAgent:
    async def discover(self) -> AgentCapabilities:
        return AgentCapabilities("fake", "Fake", "acp", (), available=False)

    async def start_session(self, cwd: Path, role: AgentRole) -> str:
        return "s0"

    async def run_task(self, *args: Any, **kwargs: Any) -> AgentTaskResult:
        return AgentTaskResult(
            agent_id="fake", role=AgentRole.IMPLEMENTER, content="", files_modified=(), success=False
        )

    async def cancel(self, session_id: str) -> None:
        return None

    async def close_session(self, session_id: str) -> None:
        return None


@pytest.mark.asyncio
async def test_langgraph_self_healing_retry_loop(tmp_path: Path) -> None:
    mem, bus, llm, verifier, agent = (
        _FakeMem(),
        _FakeBus(),
        _CountingLLM(),
        _FlakyVerifier(),
        _AvailableAgent(),
    )
    orch = LangGraphOrchestrator(
        checkpointer=InMemorySaver(),
        context_engine=ContextEngine(mem),
        strategy=OrchestrationStrategy(llm),
        agent_gateway=agent,
        llm_router=llm,
        quality_gate=QualityGateService(verifier, _FakeWs(), llm),
        approvals=_FakeApprovals(),
        event_bus=bus,
        telemetry=_FakeTelemetry(),
        memory=mem,
    )
    initial: MissionGraphState = {
        "mission_id": "msn-heal-1",
        "workspace_id": "ws-1",
        "worktree_path": str(tmp_path),
        "objective": "Run pytest and fix failing unit test",
        "mode": "mission",
        "conversation_history": "",
        "plan_steps": [],
        "context_text": "",
        "agent_output": "",
        "files_modified": [],
        "quality_passed": True,
        "quality_summary": "",
        "approved": True,
        "retry_count": 0,
        "max_retries": 2,
        "verify_feedback": "",
        "review_notes": "",
        "execution_applied": False,
    }
    _, interrupted = await orch.run(initial)
    assert interrupted is True

    out, interrupted_after = await orch.resume("msn-heal-1", approved=True)
    assert interrupted_after is False
    assert verifier.calls == 2
    assert out["retry_count"] == 1
    assert out["quality_passed"] is True
    assert out["execution_applied"] is True
    assert out["review_notes"] == "Fixed"
    assert any(e.kind == EventKind.QUALITY_RETRY for e in bus.events)
    assert any(e.kind == EventKind.REVIEW_COMPLETED for e in bus.events)
    assert any("PREVIOUS VERIFICATION FAILED" in p for p in agent.prompts)


@pytest.mark.asyncio
async def test_coding_mission_rejects_text_only_fallback(tmp_path: Path) -> None:
    mem, bus, llm, verifier = _FakeMem(), _FakeBus(), _CountingLLM(), _FlakyVerifier()
    orch = LangGraphOrchestrator(
        checkpointer=InMemorySaver(),
        context_engine=ContextEngine(mem),
        strategy=OrchestrationStrategy(llm),
        agent_gateway=_UnavailableAgent(),
        llm_router=llm,
        quality_gate=QualityGateService(verifier, _FakeWs(), llm),
        approvals=_FakeApprovals(),
        event_bus=bus,
        telemetry=_FakeTelemetry(),
        memory=mem,
    )
    initial: MissionGraphState = {
        "mission_id": "msn-noacp-1",
        "workspace_id": "ws-1",
        "worktree_path": str(tmp_path),
        "objective": "Implement signup validation",
        "mode": "mission",
        "conversation_history": "",
        "plan_steps": [],
        "context_text": "",
        "agent_output": "",
        "files_modified": [],
        "quality_passed": True,
        "quality_summary": "",
        "approved": True,
        "retry_count": 0,
        "max_retries": 2,
        "verify_feedback": "",
        "review_notes": "",
        "execution_applied": False,
    }
    await orch.run(initial)
    out, _ = await orch.resume("msn-noacp-1", approved=True)
    assert out["execution_applied"] is False
    assert out["quality_passed"] is False
    assert "text-only fallback rejected" in out["quality_summary"]
