"""Unit tests for Workspace Multi-Conversation continuity & host filesystem safety."""

from pathlib import Path
from typing import Any

import pytest

from aria.application.services.conversation_service import ConversationService
from aria.domain.entities import (
    Conversation,
    ConversationMessage,
    ExecutionMode,
    FileDiffPair,
    Mission,
    MissionStatus,
    WorktreeChangedFile,
    WorktreeSession,
)
from aria.infrastructure.git import workspace_fs


class _FakeConvRepo:
    def __init__(self) -> None:
        self.convs: dict[str, Conversation] = {}
        self.msgs: list[ConversationMessage] = []

    async def create_conversation(self, conv: Conversation) -> Conversation:
        self.convs[conv.id] = conv
        return conv

    async def get_conversation(self, conversation_id: str) -> Conversation | None:
        return self.convs.get(conversation_id)

    async def list_by_workspace(self, workspace_id: str) -> list[Conversation]:
        return [c for c in self.convs.values() if c.workspace_id == workspace_id]

    async def update_conversation(self, conv: Conversation) -> None:
        self.convs[conv.id] = conv

    async def delete_conversation(self, conversation_id: str) -> bool:
        return self.convs.pop(conversation_id, None) is not None

    async def append_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        mission_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ConversationMessage:
        m = ConversationMessage(
            seq=len(self.msgs) + 1,
            conversation_id=conversation_id,
            role=role,
            content=content,
            mission_id=mission_id,
            metadata=metadata or {},
        )
        self.msgs.append(m)
        return m

    async def list_messages(self, conversation_id: str, limit: int = 100) -> list[ConversationMessage]:
        return [m for m in self.msgs if m.conversation_id == conversation_id][-limit:]


class _FakeMissionSvc:
    def __init__(self) -> None:
        self.histories: list[str] = []

    async def dispatch_mission(
        self,
        workspace_id: str,
        workspace_path: Path,
        objective: str,
        requested_mode: ExecutionMode,
        conversation_id: str | None = None,
        worktree_session: WorktreeSession | None = None,
        conversation_history: str = "",
        on_complete: Any = None,
        engine: str = "auto",
    ) -> Mission:
        self.histories.append(conversation_history)
        m = Mission(
            id=f"msn-{len(self.histories)}",
            workspace_id=workspace_id,
            conversation_id=conversation_id,
            objective=objective,
            mode=requested_mode,
            status=MissionStatus.COMPLETED,
            final_output=f"Done: {objective}",
            worktree_path=str(worktree_session.worktree_path if worktree_session else workspace_path),
            worktree_branch=worktree_session.branch_name if worktree_session else "HEAD",
        )
        if on_complete is not None:
            await on_complete(m, {"quality_passed": True, "quality_summary": "OK"})
        return m


class _FakeWsPort:
    def __init__(self) -> None:
        self.ensured: list[str] = []

    def create_worktree(self, mission_id: str, workspace_id: str, repo_root: Path) -> WorktreeSession:
        return WorktreeSession(mission_id, workspace_id, repo_root, repo_root, f"aria/{mission_id}", "HEAD")

    def ensure_worktree(self, key_id: str, workspace_id: str, repo_root: Path) -> WorktreeSession:
        self.ensured.append(key_id)
        return WorktreeSession(key_id, workspace_id, repo_root, repo_root, f"aria/{key_id}", "HEAD")

    def list_changed_files(self, worktree_path: Path) -> list[WorktreeChangedFile]:
        return []

    def get_diff_pair(self, worktree_path: Path, file_path: str) -> FileDiffPair:
        return FileDiffPair(file_path, "", "")

    def merge_worktree(self, session: WorktreeSession, commit_message: str) -> dict[str, Any]:
        return {"merged": True}

    def discard_worktree(self, session: WorktreeSession) -> None:
        return None


@pytest.mark.asyncio
async def test_multi_turn_conversation_reuses_worktree_and_history(tmp_path: Path) -> None:
    repo = _FakeConvRepo()
    msvc = _FakeMissionSvc()
    ws = _FakeWsPort()
    svc = ConversationService(convs=repo, missions=msvc, workspaces=ws)  # type: ignore[arg-type]

    c1 = await svc.create_conversation("ws1", tmp_path, "New Thread")
    c2 = await svc.create_conversation("ws1", tmp_path, "Second Thread")
    assert c1.id != c2.id

    await svc.send_turn(c1, tmp_path, "Explain project setup", ExecutionMode.DIRECT)
    assert c1.title == "Explain project setup"
    await svc.send_turn(c1, tmp_path, "Now add test case", ExecutionMode.TEAM)

    assert len(ws.ensured) == 4  # 2 create + 2 turn reuses
    assert ws.ensured[0] == c1.id and ws.ensured[2] == c1.id and ws.ensured[3] == c1.id
    assert "Explain project setup" in msvc.histories[1]
    msgs = await repo.list_messages(c1.id)
    assert [m.role for m in msgs] == ["user", "assistant", "user", "assistant"]


def test_workspace_fs_browse_and_traversal_guard(tmp_path: Path) -> None:
    sub = tmp_path / "src"
    sub.mkdir()
    (sub / "main.py").write_text("print(1)", encoding="utf-8")

    browsed = workspace_fs.browse_directories(str(tmp_path))
    assert any(e["name"] == "src" for e in browsed["entries"])
    assert workspace_fs.read_workspace_file(tmp_path, "src/main.py") == "print(1)"

    with pytest.raises(PermissionError):
        workspace_fs.read_workspace_file(tmp_path, "../../etc/passwd")


@pytest.mark.asyncio
async def test_quality_gate_skips_compile_for_readonly_tasks(tmp_path: Path) -> None:
    from unittest.mock import AsyncMock, MagicMock

    from aria.application.quality.quality_gate import QualityGateService
    from aria.domain.entities import QualityVerdict

    verifier = MagicMock()
    verifier.verify_workspace = AsyncMock(
        return_value=QualityVerdict(passed=True, checks_run=("gradle-compile",), summary="OK")
    )
    ws = MagicMock()
    ws.list_changed_files.return_value = []
    llm = MagicMock()

    gate = QualityGateService(verifier, ws, llm)
    res_readonly = await gate.evaluate(tmp_path, "coba kamu rangkum projek ini udah sampai mana")
    assert res_readonly.passed is True
    assert res_readonly.summary == ""
    verifier.verify_workspace.assert_not_awaited()

    res_explicit = await gate.evaluate(tmp_path, "compile and verify gradle build")
    assert res_explicit.summary == "OK"
    verifier.verify_workspace.assert_awaited_once()
