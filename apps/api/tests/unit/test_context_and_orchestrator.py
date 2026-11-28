"""Unit tests for ContextEngine and LangGraphOrchestrator using in-memory fakes ($0)."""

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from aria.application.context.context_engine import ContextEngine
from aria.application.orchestration.langgraph_engine import (
    LangGraphOrchestrator,
    MissionGraphState,
)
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
from aria.domain.events import DomainEvent


class FakeMemory:
    def __init__(self) -> None:
        self.saved: list[str] = []

    async def save_finding(
        self, workspace_id: str, title: str, content: str, tags: tuple[str, ...]
    ) -> MemoryEntry:
        self.saved.append(title)
        return MemoryEntry("m1", workspace_id, title, content, tags, True, 1.0)

    async def hybrid_search(self, workspace_id: str, query: str, limit: int = 5) -> list[MemoryEntry]:
        return [MemoryEntry("m0", workspace_id, "Arch Rule", "Use Clean Architecture", ("arch",), True, 0.9)]


class FakeLLM:
    def provider_status(self) -> list[dict[str, Any]]:
        return [{"id": "fake", "configured": True}]

    async def complete(self, system: str, prompt: str, role: AgentRole) -> dict[str, Any]:
        return {"provider": "fake", "model": "fake-0", "content": "1. Step one\n2. Step two"}


class FakeAgent:
    async def discover(self) -> AgentCapabilities:
        return AgentCapabilities("fake-acp", "Fake ACP", "ACP/1.0", (AgentRole.IMPLEMENTER,), available=True)

    async def start_session(self, cwd: Path, role: AgentRole) -> str:
        return "sess-1"

    async def run_task(
        self,
        session_id: str,
        prompt: str,
        role: AgentRole,
        on_event: Callable[[DomainEvent], Awaitable[None]],
        on_permission: Callable[[ApprovalRequest], Awaitable[bool]],
        mission_id: str,
    ) -> AgentTaskResult:
        return AgentTaskResult("fake-acp", role, "Implemented cleanly.", ("main.py",), success=True)

    async def cancel(self, session_id: str) -> None:
        return None

    async def close_session(self, session_id: str) -> None:
        return None


class FakeWorkspace:
    def create_worktree(self, mission_id: str, workspace_id: str, repo_root: Path) -> WorktreeSession:
        return WorktreeSession(mission_id, workspace_id, repo_root, repo_root, "aria/test", "HEAD")

    def ensure_worktree(self, key_id: str, workspace_id: str, repo_root: Path) -> WorktreeSession:
        return WorktreeSession(key_id, workspace_id, repo_root, repo_root, f"aria/{key_id}", "HEAD")

    def list_changed_files(self, worktree_path: Path) -> list[WorktreeChangedFile]:
        return []

    def get_diff_pair(self, worktree_path: Path, file_path: str) -> FileDiffPair:
        return FileDiffPair(file_path, "", "")

    def merge_worktree(self, session: WorktreeSession, commit_message: str) -> dict[str, Any]:
        return {"merged": True}

    def discard_worktree(self, session: WorktreeSession) -> None:
        return None


class FakeVerifier:
    async def verify_workspace(self, worktree_path: Path, stack_hint: str = "") -> QualityVerdict:
        return QualityVerdict(True, ("ruff",), "python checks passed: ruff")


class FakeApprovals:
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
        if req := self.items.get(approval_id):
            req.status = status
            return req
        return None

    async def list_pending(self, mission_id: str | None = None) -> list[ApprovalRequest]:
        return [a for a in self.items.values() if a.status == ApprovalStatus.PENDING]


class FakeBus:
    def __init__(self) -> None:
        self.events: list[DomainEvent] = []

    async def publish(self, event: DomainEvent) -> None:
        self.events.append(event)


class FakeTelemetry:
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


@pytest.mark.asyncio
async def test_context_engine_progressive_disclosure(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_text("Follow clean architecture.", encoding="utf-8")
    (tmp_path / "app.py").write_text("def hello() -> str:\n    return 'hi'\n", encoding="utf-8")
    engine = ContextEngine(memory_store=FakeMemory(), default_budget_chars=5000)
    txt, manifest = await engine.build_context(
        "m1", "ws1", tmp_path, "Update app.py greeting", AgentRole.IMPLEMENTER
    )
    assert "AGENTS.md" in manifest.rules_loaded
    assert "app.py" in manifest.attached_files
    assert manifest.memory_hits == 1
    assert "Follow clean architecture." in txt


@pytest.mark.asyncio
async def test_langgraph_mission_interrupt_and_resume(tmp_path: Path) -> None:
    mem = FakeMemory()
    approvals = FakeApprovals()
    bus = FakeBus()
    llm = FakeLLM()
    orch = LangGraphOrchestrator(
        checkpointer=InMemorySaver(),
        context_engine=ContextEngine(mem),
        strategy=OrchestrationStrategy(llm),
        agent_gateway=FakeAgent(),
        llm_router=llm,
        quality_gate=QualityGateService(FakeVerifier(), FakeWorkspace(), llm),
        approvals=approvals,
        event_bus=bus,
        telemetry=FakeTelemetry(),
        memory=mem,
    )
    initial: MissionGraphState = {
        "mission_id": "msn-test-1",
        "workspace_id": "ws-test",
        "worktree_path": str(tmp_path),
        "objective": "Refactor login screen",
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
    assert len(approvals.items) == 1

    out, interrupted_after = await orch.resume("msn-test-1", approved=True)
    assert interrupted_after is False
    assert len(approvals.items) == 1
    assert out["agent_output"] == "Implemented cleanly."
    assert out["quality_passed"] is True
    assert len(mem.saved) == 1
