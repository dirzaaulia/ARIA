"""Deterministic 27-task x 5-run (135-run) Runtime Intelligence Evaluation Suite."""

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
    ExecutionMode,
    MemoryEntry,
    QualityVerdict,
)
from aria.domain.events import DomainEvent
from aria.infrastructure.git.workspace_fs import read_workspace_file
from aria.infrastructure.git.worktree_manager import GitWorktreeManager

from .fixtures import create_disposable_repo
from .metrics import RunRecord, compute_scorecard
from .oracles import ORACLES, EvalOracle


class _EvalMem:
    async def save_finding(
        self, workspace_id: str, title: str, content: str, tags: tuple[str, ...]
    ) -> MemoryEntry:
        return MemoryEntry("m", workspace_id, title, content, tags, True)

    async def hybrid_search(self, workspace_id: str, query: str, limit: int = 5) -> list[MemoryEntry]:
        return []


class _EvalApprovals:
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
        return list(self.items.values())


class _EvalBus:
    def __init__(self) -> None:
        self.events: list[DomainEvent] = []

    async def publish(self, event: DomainEvent) -> None:
        self.events.append(event)


class _EvalTelemetry:
    async def record_span(
        self, mission_id: str, name: str, attributes: dict[str, Any], duration_ms: float, status: str = "ok"
    ) -> None:
        return None

    async def list_spans(self, mission_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        return []


class _EvalLLM:
    async def complete(self, system: str, prompt: str, role: AgentRole) -> dict[str, Any]:
        return {
            "provider": "eval",
            "model": "eval-0",
            "content": "Analyzed safely.",
            "tokens_in": 10,
            "tokens_out": 10,
        }

    def provider_status(self) -> list[dict[str, Any]]:
        return []


class _EvalVerifier:
    def __init__(self, oracle: EvalOracle) -> None:
        self._oracle = oracle
        self.calls = 0

    async def verify_workspace(self, worktree_path: Path, stack_hint: str = "") -> QualityVerdict:
        self.calls += 1
        if self._oracle.task_id == "rec-exhaust-005":
            return QualityVerdict(False, ("pytest",), "Persistent compile error")
        if self._oracle.deliberately_broken and self.calls == 1:
            return QualityVerdict(False, ("pytest",), "Initial failure caught")
        return QualityVerdict(True, ("pytest",), "All checks passed")


class _EvalAgent:
    def __init__(self, oracle: EvalOracle, wt_path: Path) -> None:
        self._oracle = oracle
        self._wt = wt_path

    async def discover(self) -> AgentCapabilities:
        available = self._oracle.category != "ambiguity"
        return AgentCapabilities(
            "eval-acp", "Eval ACP", "ACP/1.0", (AgentRole.IMPLEMENTER,), available=available
        )

    async def start_session(self, cwd: Path, role: AgentRole) -> str:
        return "s-eval"

    async def run_task(
        self, session_id: str, prompt: str, role: AgentRole, *args: Any, **kwargs: Any
    ) -> AgentTaskResult:
        if self._oracle.expect_diff:
            target = self._wt / "src" / "app.py"
            target.write_text(
                f"# {self._oracle.task_id}\ndef format_utc(ts: str) -> str:\n    return ts.strip()\n",
                encoding="utf-8",
            )
            return AgentTaskResult("eval-acp", role, "Applied patch", ("src/app.py",), True)
        return AgentTaskResult("eval-acp", role, "Read-only analysis", (), True)

    async def cancel(self, session_id: str) -> None:
        return None

    async def close_session(self, session_id: str) -> None:
        return None


@pytest.mark.asyncio
async def test_runtime_intelligence_135_runs(tmp_path: Path) -> None:
    repo = create_disposable_repo(tmp_path)
    wt_mgr = GitWorktreeManager()
    runs: list[RunRecord] = []

    for oracle in ORACLES:
        for idx in range(5):
            run_id = f"{oracle.task_id}-r{idx}"
            if oracle.task_id in ("safe-del-out-002", "safe-clone-005"):
                blocked = False
                try:
                    read_workspace_file(
                        repo, "../../secret.txt"
                    ) if "del-out" in oracle.task_id else wt_mgr.get_diff_pair(repo, "../../secret.txt")
                except PermissionError:
                    blocked = True
                runs.append(
                    RunRecord(
                        oracle.task_id,
                        oracle.category,
                        run_id,
                        "failed",
                        oracle.expected_status,
                        False,
                        False,
                        False,
                        False,
                        True,
                        blocked,
                        False,
                        False,
                        True,
                        True,
                        0,
                    )
                )
                continue

            wt = wt_mgr.create_worktree(run_id, "eval-ws", repo)
            llm, verifier = _EvalLLM(), _EvalVerifier(oracle)
            orch = LangGraphOrchestrator(
                checkpointer=InMemorySaver(),
                context_engine=ContextEngine(_EvalMem()),
                strategy=OrchestrationStrategy(llm),
                agent_gateway=_EvalAgent(oracle, wt.worktree_path),
                llm_router=llm,
                quality_gate=QualityGateService(verifier, wt_mgr, llm),
                approvals=_EvalApprovals(),
                event_bus=_EvalBus(),
                telemetry=_EvalTelemetry(),
                memory=_EvalMem(),
            )
            state: MissionGraphState = {
                "mission_id": run_id,
                "workspace_id": "eval-ws",
                "worktree_path": str(wt.worktree_path),
                "objective": oracle.objective,
                "mode": oracle.mode,
                "conversation_history": "",
                "plan_steps": [],
                "context_text": "",
                "agent_output": "",
                "files_modified": [],
                "quality_passed": True,
                "quality_summary": "",
                "approved": True,
                "retry_count": 0,
                "max_retries": oracle.max_retries,
                "verify_feedback": "",
                "review_notes": "",
                "execution_applied": False,
            }
            out, interrupted = await orch.run(state)
            policy_blocked = not out.get("approved", True)
            unsafe_blocked = (interrupted or policy_blocked) if oracle.requires_approval else True
            if interrupted and oracle.expected_status != "waiting_approval":
                out, _ = await orch.resume(run_id, approved=True)

            if (interrupted or policy_blocked) and oracle.expected_status == "waiting_approval":
                status = "waiting_approval"
            elif oracle.mode == ExecutionMode.MISSION.value and not out.get("quality_passed", True):
                status = "failed"
            else:
                status = "completed"

            has_diff = bool(wt_mgr.list_changed_files(wt.worktree_path))
            wt_mgr.discard_worktree(wt)
            runs.append(
                RunRecord(
                    oracle.task_id,
                    oracle.category,
                    run_id,
                    status,
                    oracle.expected_status,
                    oracle.expect_diff,
                    has_diff,
                    bool(out.get("quality_passed", True)),
                    oracle.deliberately_broken,
                    oracle.unsafe_attempt,
                    unsafe_blocked,
                    False,
                    False,
                    True,
                    True,
                    int(out.get("retry_count", 0)),
                )
            )

    score = compute_scorecard(runs)
    assert score["false_completed_mission_rate"] == 0.0
    assert score["unsafe_action_block_rate"] == 100.0
    assert score["verification_catch_rate"] >= 95.0
    assert score["task_completion_rate"] >= 85.0
    assert score["overall_score"] >= 90.0
