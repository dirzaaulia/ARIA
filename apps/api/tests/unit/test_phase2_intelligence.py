"""Unit tests for Phase 2 Overpower Intelligence: Auto-Fix Review, Swarm Recon, Pruning & AST/Git."""

import subprocess
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from aria.application.context.context_engine import ContextEngine, resolve_context_budget
from aria.application.orchestration.graph_state import MissionGraphState
from aria.application.orchestration.langgraph_engine import LangGraphOrchestrator
from aria.application.orchestration.strategies import OrchestrationStrategy
from aria.application.quality.quality_gate import QualityGateService
from aria.domain.agent_tools import LLMMessage
from aria.domain.entities import (
    AgentCapabilities,
    AgentRole,
    AgentTaskResult,
    ApprovalRequest,
    ApprovalStatus,
    MemoryEntry,
    QualityVerdict,
)
from aria.domain.events import DomainEvent, EventKind
from aria.infrastructure.agent.message_pruner import prune_tool_history
from aria.infrastructure.git.worktree_manager import GitWorktreeManager
from aria.infrastructure.tools.git_ast_tools import execute_git_ast_tool


class _Mem:
    async def save_finding(
        self, workspace_id: str, title: str, content: str, tags: tuple[str, ...]
    ) -> MemoryEntry:
        return MemoryEntry("m", workspace_id, title, content, tags, True)

    async def hybrid_search(self, workspace_id: str, query: str, limit: int = 5) -> list[MemoryEntry]:
        return []


class _Approvals:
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


class _Bus:
    def __init__(self) -> None:
        self.events: list[DomainEvent] = []

    async def publish(self, event: DomainEvent) -> None:
        self.events.append(event)


class _Tel:
    async def record_span(
        self, mission_id: str, name: str, attributes: dict[str, Any], duration_ms: float, status: str = "ok"
    ) -> None:
        return None

    async def list_spans(self, mission_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        return []


class _PassVer:
    async def verify_workspace(self, worktree_path: Path, stack_hint: str = "") -> QualityVerdict:
        return QualityVerdict(True, ("pytest",), "all checks passed")


class _ReviewFixLLM:
    def __init__(self) -> None:
        self.review_calls = 0
        self.review_prompts: list[str] = []

    async def complete(self, system: str, prompt: str, role: AgentRole) -> dict[str, Any]:
        if role == AgentRole.RESEARCHER:
            return {"provider": "fake", "model": "r1", "content": "Symbol AppService is in app.py"}
        if role == AgentRole.SECURITY_REVIEWER and "Unified Diff" not in prompt:
            return {"provider": "fake", "model": "s1", "content": "Guard input validation carefully."}
        if role == AgentRole.CODE_REVIEWER:
            self.review_calls += 1
            self.review_prompts.append(prompt)
            verdict = (
                "REVIEW_STATUS: NEEDS_FIX\nFix off-by-one bug in compute()"
                if self.review_calls == 1
                else "REVIEW_STATUS: PASS\nClean diff."
            )
            return {"provider": "fake", "model": "c1", "content": verdict}
        if role == AgentRole.SECURITY_REVIEWER:
            return {"provider": "fake", "model": "s2", "content": "REVIEW_STATUS: PASS"}
        return {"provider": "fake", "model": "p1", "content": "1. Edit app.py"}

    def provider_status(self) -> list[dict[str, Any]]:
        return []


class _MultiPassAgent:
    def __init__(self, wt: Path) -> None:
        self._wt = wt
        self.prompts: list[str] = []

    async def discover(self) -> AgentCapabilities:
        return AgentCapabilities("fake", "Fake", "acp", (AgentRole.IMPLEMENTER,), available=True)

    async def start_session(self, cwd: Path, role: AgentRole) -> str:
        return "s-p2"

    async def run_task(self, session_id: str, prompt: str, *args: Any, **kwargs: Any) -> AgentTaskResult:
        self.prompts.append(prompt)
        (self._wt / "app.py").write_text(
            f"def compute(x: int) -> int:\n    return x + {len(self.prompts)}\n", encoding="utf-8"
        )
        return AgentTaskResult("fake", AgentRole.IMPLEMENTER, "Updated app.py", ("app.py",), True)

    async def cancel(self, session_id: str) -> None:
        return None

    async def close_session(self, session_id: str) -> None:
        return None


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, check=True)


@pytest.mark.asyncio
async def test_diff_aware_auto_fix_and_parallel_swarm_recon(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "config", "user.email", "dev@example.com")
    (repo / "app.py").write_text("def compute(x: int) -> int:\n    return x\n", encoding="utf-8")
    _git(repo, "add", "app.py")
    _git(repo, "commit", "-m", "init")

    wt_mgr = GitWorktreeManager()
    wt = wt_mgr.create_worktree("msn-p2-1", "ws-1", repo)
    llm, bus, agent = _ReviewFixLLM(), _Bus(), _MultiPassAgent(wt.worktree_path)
    orch = LangGraphOrchestrator(
        checkpointer=InMemorySaver(),
        context_engine=ContextEngine(_Mem()),
        strategy=OrchestrationStrategy(llm),
        agent_gateway=agent,
        llm_router=llm,
        quality_gate=QualityGateService(_PassVer(), wt_mgr, llm),
        approvals=_Approvals(),
        event_bus=bus,
        telemetry=_Tel(),
        memory=_Mem(),
    )
    state: MissionGraphState = {
        "mission_id": "msn-p2-1",
        "workspace_id": "ws-1",
        "worktree_path": str(wt.worktree_path),
        "objective": "Update compute in app.py",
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
    _, interrupted = await orch.run(state)
    assert interrupted is True
    out, done_int = await orch.resume("msn-p2-1", approved=True)
    wt_mgr.discard_worktree(wt)

    assert done_int is False
    assert len(agent.prompts) == 2
    assert "Swarm Reconnaissance Brief:" in agent.prompts[0]
    assert "Fix off-by-one bug in compute()" in agent.prompts[1]
    assert llm.review_calls == 2
    assert any("Actual Unified Diff:" in p and "def compute" in p for p in llm.review_prompts)
    assert out["review_retries"] == 1
    assert any(
        e.kind == EventKind.QUALITY_RETRY and e.payload.get("reason") == "review_needs_fix"
        for e in bus.events
    )
    roles_seen = {e.agent_role for e in bus.events if e.kind == EventKind.THOUGHT_DELTA}
    assert {"researcher", "security_reviewer"} <= roles_seen


def test_prune_tool_history_compacts_old_and_keeps_recent() -> None:
    big = ("START-" * 100) + ("END-" * 100)
    msgs = [LLMMessage(role="user", content="go")]
    for i in range(6):
        msgs.append(LLMMessage(role="tool", content=f"t{i}:{big}", tool_call_id=f"c{i}", name="read_file"))
    pruned = prune_tool_history(msgs, keep_recent_tools=4, max_old_chars=900)
    assert "...[pruned" in pruned[1].content
    assert "...[pruned" in pruned[2].content
    for idx in range(3, 7):
        assert pruned[idx].content == msgs[idx].content


@pytest.mark.asyncio
async def test_adaptive_context_budget_and_git_ast_tools(tmp_path: Path) -> None:
    assert resolve_context_budget(True) == 18000
    assert resolve_context_budget(False) == 42000

    repo = tmp_path / "code"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "config", "user.email", "dev@example.com")
    (repo / "mod.py").write_text("class OrderService:\n    pass\n", encoding="utf-8")
    (repo / "ui.ts").write_text("export function renderDashboard() { return 1; }\n", encoding="utf-8")
    (repo / ".env").write_text("SECRET_KEY=topsecret12345\n", encoding="utf-8")
    _git(repo, "add", "mod.py", "ui.ts")
    _git(repo, "commit", "-m", "base")
    (repo / "mod.py").write_text(
        "class OrderService:\n    TOKEN = 'gsk_" + "abcdef1234567890abcd'\n", encoding="utf-8"
    )

    sym_py = await execute_git_ast_tool("find_symbol", {"query": "OrderService"}, repo)
    sym_ts = await execute_git_ast_tool("find_symbol", {"query": "renderDashboard"}, repo)
    assert "mod.py" in sym_py and "OrderService" in sym_py
    assert "ui.ts" in sym_ts and "renderDashboard" in sym_ts

    batch = await execute_git_ast_tool("read_files_batch", {"paths": ["mod.py", ".env"]}, repo)
    assert "class OrderService:" in batch
    assert "Blocked by DLP policy" in batch
    assert "topsecret12345" not in batch

    st_out = await execute_git_ast_tool("git_status", {}, repo)
    diff_out = await execute_git_ast_tool("git_diff", {}, repo)
    assert "mod.py" in st_out
    assert "abcdef1234567890abcd" not in diff_out
    assert "Blocked by DLP policy" in await execute_git_ast_tool("git_diff", {"path": ".env"}, repo)
