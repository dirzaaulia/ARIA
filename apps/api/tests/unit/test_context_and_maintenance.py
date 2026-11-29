"""Unit tests for Context->Plan ordering, ranked repo map, compaction & auto-qualifier."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from aria.application.context.context_engine import ContextEngine
from aria.application.context.repo_ranker import build_ranked_repo_map
from aria.application.orchestration.graph_state import MissionGraphState
from aria.application.orchestration.langgraph_engine import LangGraphOrchestrator
from aria.application.orchestration.strategies import OrchestrationStrategy
from aria.application.quality.quality_gate import QualityGateService
from aria.application.services.compaction import ConversationCompactor
from aria.domain.entities import (
    AgentCapabilities,
    AgentRole,
    AgentTaskResult,
    ApprovalRequest,
    ApprovalStatus,
    ConversationMessage,
    FileDiffPair,
    MemoryEntry,
    WorktreeChangedFile,
    WorktreeSession,
)
from aria.domain.events import DomainEvent
from aria.domain.model_registry import ModelLifecycle, RegisteredModel
from aria.infrastructure.android.android_toolkit import AndroidAndStackVerifier
from aria.infrastructure.config.settings import Settings
from aria.infrastructure.llm.maintenance_worker import ModelMaintenanceWorker


class _LocalRegRepo:
    def __init__(self, initial: list[RegisteredModel]) -> None:
        self.items: dict[str, RegisteredModel] = {m.id: m for m in initial}

    async def upsert_many(self, models: list[RegisteredModel]) -> int:
        return len(models)

    async def list_models(
        self, status: ModelLifecycle | None = None, gateway: str | None = None
    ) -> list[RegisteredModel]:
        return list(self.items.values())

    async def get_model(self, registry_id: str) -> RegisteredModel | None:
        return self.items.get(registry_id)

    async def update_health(self, registry_id: str, **kwargs: Any) -> None:
        return None

    async def update_qualification(self, registry_id: str, **kwargs: Any) -> None:
        return None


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
    async def publish(self, event: DomainEvent) -> None:
        return None


class _LocalTel:
    async def record_span(
        self, mission_id: str, name: str, attributes: dict[str, Any], duration_ms: float, status: str = "ok"
    ) -> None:
        return None

    async def list_spans(self, mission_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        return []


class _OkAgent:
    async def discover(self) -> AgentCapabilities:
        return AgentCapabilities("fake", "Fake", "acp", (), available=True)

    async def start_session(self, cwd: Path, role: AgentRole) -> str:
        return "s0"

    async def run_task(self, *args: Any, **kwargs: Any) -> AgentTaskResult:
        return AgentTaskResult("fake", AgentRole.IMPLEMENTER, "Done", ("app.py",), True)

    async def cancel(self, session_id: str) -> None:
        return None

    async def close_session(self, session_id: str) -> None:
        return None


def test_ranked_repo_map_overcomes_alphabetical_cutoff(tmp_path: Path) -> None:
    noise_dir = tmp_path / "apps" / "aaa_noise"
    noise_dir.mkdir(parents=True)
    for i in range(45):
        (noise_dir / f"aaa_{i:02d}.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "apps" / "api").mkdir(parents=True)
    (tmp_path / "apps" / "api" / "auth_service.py").write_text("def verify_token(): pass\n", encoding="utf-8")
    (tmp_path / "apps" / "web").mkdir(parents=True)
    (tmp_path / "apps" / "web" / "NavBar.tsx").write_text("export function NavBar() {}\n", encoding="utf-8")

    repo_map = build_ranked_repo_map(tmp_path, objective="Fix auth_service login token", max_files=20)
    assert "apps/api/auth_service.py" in repo_map
    assert "apps/web/NavBar.tsx" in repo_map


@pytest.mark.asyncio
async def test_context_runs_before_plan_and_compacts_history(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_text("Rule: pure domain", encoding="utf-8")
    seen_contexts: list[str] = []

    class _SpyStrategy(OrchestrationStrategy):
        async def draft_plan(self, objective: str, context_summary: str, mode: Any) -> list[str]:
            seen_contexts.append(context_summary)
            return ["Step 1"]

    class _LLM:
        def provider_status(self) -> list[dict[str, Any]]:
            return []

        async def complete(self, system: str, prompt: str, role: AgentRole) -> dict[str, Any]:
            return {"provider": "fake", "model": "fake", "content": "- Compacted prior summary"}

    llm = _LLM()
    orch = LangGraphOrchestrator(
        checkpointer=InMemorySaver(),
        context_engine=ContextEngine(_LocalMem()),
        strategy=_SpyStrategy(llm),
        agent_gateway=_OkAgent(),
        llm_router=llm,
        quality_gate=QualityGateService(AndroidAndStackVerifier(), _LocalWs(), llm),
        approvals=_LocalApprovals(),
        event_bus=_LocalBus(),
        telemetry=_LocalTel(),
    )
    state: MissionGraphState = {
        "mission_id": "msn-ctx-plan",
        "workspace_id": "ws-1",
        "worktree_path": str(tmp_path),
        "objective": "Explain AGENTS.md",
        "mode": "direct",
        "conversation_history": "",
        "plan_steps": [],
        "context_text": "",
        "agent_output": "",
        "files_modified": [],
        "quality_passed": True,
        "quality_summary": "",
        "approved": True,
        "retry_count": 0,
        "max_retries": 0,
        "verify_feedback": "",
        "review_notes": "",
        "execution_applied": False,
    }
    await orch.run(state)
    assert seen_contexts and "Rule: pure domain" in seen_contexts[0]

    long_msgs = [
        ConversationMessage(i, "c1", "user" if i % 2 == 0 else "assistant", f"Turn {i} " + ("x" * 700))
        for i in range(10)
    ]
    hist = await ConversationCompactor(llm).build_history(long_msgs, max_chars=2500, keep_recent=3)
    assert "Compacted Prior Context" in hist
    assert "Turn 9" in hist


@pytest.mark.asyncio
async def test_maintenance_worker_rate_limited_batch() -> None:
    repo = _LocalRegRepo(
        [
            RegisteredModel("groq:m1", "Groq", "groq", "m1", "M1", status=ModelLifecycle.DISCOVERED),
            RegisteredModel("groq:m2", "Groq", "groq", "m2", "M2", status=ModelLifecycle.RECHECK),
            RegisteredModel("groq:m3", "Groq", "groq", "m3", "M3", status=ModelLifecycle.DISCOVERED),
            RegisteredModel("nvidia:u", "NVIDIA", "nvidia", "m4", "M4", status=ModelLifecycle.DISCOVERED),
            RegisteredModel(
                "groq:cd",
                "Groq",
                "groq",
                "cd",
                "Cooldown",
                status=ModelLifecycle.DEGRADED,
                cooldown_until=datetime(2099, 1, 1, tzinfo=UTC),
            ),
        ]
    )

    class _FakeQualifier:
        def __init__(self) -> None:
            self.probed: list[str] = []

        async def qualify_model(self, registry_id: str) -> dict[str, Any]:
            self.probed.append(registry_id)
            return {"id": registry_id, "status": "active"}

    class _FakeDisc:
        async def discover_all(self) -> dict[str, Any]:
            return {"discovered_total": 0}

    qual = _FakeQualifier()
    worker = ModelMaintenanceWorker(
        Settings(groq_api_key="gsk-test", auto_qualify_batch_size=2),
        _FakeDisc(),  # type: ignore[arg-type]
        qual,  # type: ignore[arg-type]
        repo,
        batch_delay_s=0.0,
        startup_delay_s=0.0,
    )
    summary = await worker.run_once()
    assert summary["probed"] == 2
    assert summary["promoted_active"] == 2
    assert "nvidia:u" not in qual.probed
    assert "groq:cd" not in qual.probed
