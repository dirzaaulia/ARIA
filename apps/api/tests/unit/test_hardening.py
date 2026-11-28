"""Unit tests for Round 2 security, git, rate-limit, and restart-safe hardening."""

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi import Response

from aria.application.services.mission_helpers import (
    persist_fallback_reply,
    reconcile_stale_running_missions,
)
from aria.domain.entities import (
    Conversation,
    ConversationMessage,
    ExecutionMode,
    Mission,
    MissionStatus,
)
from aria.domain.events import DomainEvent
from aria.infrastructure.git.workspace_fs import (
    clone_git_repository,
    read_workspace_file,
)
from aria.infrastructure.git.worktree_manager import GitWorktreeManager
from aria.presentation.middleware import SlidingWindowRateLimiter, apply_security_headers


def test_read_workspace_file_enforces_2mb_limit(tmp_path: Path) -> None:
    big = tmp_path / "huge.log"
    big.write_bytes(b"x" * (2 * 1024 * 1024 + 1))
    with pytest.raises(ValueError, match="2 MB"):
        read_workspace_file(tmp_path, "huge.log")


@pytest.mark.asyncio
async def test_clone_uses_extra_header_instead_of_url_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured_args: list[tuple[str, ...]] = []

    async def fake_exec(*args: str, **kwargs: Any) -> Any:
        captured_args.append(args)
        proc = AsyncMock()
        proc.communicate = AsyncMock(return_value=(b"", b""))
        proc.returncode = 0
        return proc

    monkeypatch.setattr("asyncio.create_subprocess_exec", fake_exec)
    await clone_git_repository(
        "https://github.com/org/repo.git", tmp_path, username="u", token="secret-tok"
    )
    cmd = captured_args[0]
    assert "secret-tok" not in " ".join(cmd)
    assert any("http.extraHeader=Authorization: Basic " in a for a in cmd)
    assert "https://github.com/org/repo.git" in cmd


def test_rate_limiter_and_security_headers() -> None:
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60.0)
    assert limiter.allow("10.0.0.1") is True
    assert limiter.allow("10.0.0.1") is True
    assert limiter.allow("10.0.0.1") is False
    assert limiter.allow("10.0.0.2") is True

    resp = apply_security_headers(Response())
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["Referrer-Policy"] == "no-referrer"


class _FakeConvRepo:
    def __init__(self) -> None:
        self.appended: list[tuple[str, str, str, str | None]] = []

    async def create_conversation(self, conv: Conversation) -> Conversation:
        return conv

    async def get_conversation(self, conversation_id: str) -> Conversation | None:
        return None

    async def list_by_workspace(self, workspace_id: str) -> list[Conversation]:
        return []

    async def update_conversation(self, conv: Conversation) -> None:
        return None

    async def delete_conversation(self, conversation_id: str) -> bool:
        return True

    async def append_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        mission_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ConversationMessage:
        self.appended.append((conversation_id, role, content, mission_id))
        return ConversationMessage(
            seq=1,
            conversation_id=conversation_id,
            role=role,
            content=content,
            mission_id=mission_id,
            metadata=metadata or {},
        )

    async def list_messages(self, conversation_id: str, limit: int = 100) -> list[ConversationMessage]:
        return []


@pytest.mark.asyncio
async def test_persist_fallback_reply_after_restart() -> None:
    repo = _FakeConvRepo()
    msn = Mission(
        id="msn-1",
        workspace_id="ws-1",
        conversation_id="conv-1",
        objective="Test",
        mode=ExecutionMode.MISSION,
        status=MissionStatus.COMPLETED,
        final_output="Done!",
    )
    await persist_fallback_reply(repo, msn, {"quality_passed": True})
    assert repo.appended == [("conv-1", "assistant", "Done!", "msn-1")]


class _FakeMissionRepo:
    def __init__(self, items: list[Mission]) -> None:
        self.items = {m.id: m for m in items}

    async def create_mission(self, mission: Mission) -> Mission:
        self.items[mission.id] = mission
        return mission

    async def update_mission(self, mission: Mission) -> None:
        self.items[mission.id] = mission

    async def get_mission(self, mission_id: str) -> Mission | None:
        return self.items.get(mission_id)

    async def list_missions(self, limit: int = 30) -> list[Mission]:
        return list(self.items.values())[:limit]

    async def append_event(self, event: DomainEvent) -> None:
        return None

    async def list_events(self, mission_id: str) -> list[DomainEvent]:
        return []


@pytest.mark.asyncio
async def test_reconcile_stale_running_missions() -> None:
    stale = Mission(
        id="msn-stale",
        workspace_id="ws-1",
        conversation_id="conv-1",
        objective="Long task",
        mode=ExecutionMode.MISSION,
        status=MissionStatus.RUNNING,
    )
    done = Mission(
        id="msn-ok",
        workspace_id="ws-1",
        conversation_id="conv-1",
        objective="Done",
        mode=ExecutionMode.DIRECT,
        status=MissionStatus.COMPLETED,
    )
    m_repo = _FakeMissionRepo([stale, done])
    c_repo = _FakeConvRepo()
    count = await reconcile_stale_running_missions(m_repo, c_repo)
    assert count == 1
    assert m_repo.items["msn-stale"].status == MissionStatus.FAILED
    assert m_repo.items["msn-stale"].error == "Interrupted by server restart"
    assert m_repo.items["msn-ok"].status == MissionStatus.COMPLETED
    assert len(c_repo.appended) == 1


def test_get_diff_pair_blocks_path_traversal(tmp_path: Path) -> None:
    wt = tmp_path / "wt"
    wt.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("top-secret", encoding="utf-8")

    mgr = GitWorktreeManager()
    with pytest.raises(PermissionError, match="Path traversal"):
        mgr.get_diff_pair(wt, "../secret.txt")


@pytest.mark.asyncio
async def test_clone_blocks_traversal_and_invalid_schemes(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Invalid repository URL"):
        await clone_git_repository("file:///etc/passwd", tmp_path)
    with pytest.raises(ValueError, match="Invalid repository URL"):
        await clone_git_repository("--upload-pack=evil", tmp_path)
    with pytest.raises(PermissionError, match="Invalid folder_name"):
        await clone_git_repository("https://github.com/org/repo.git", tmp_path, folder_name="../escape")
