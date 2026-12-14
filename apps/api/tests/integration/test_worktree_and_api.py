"""Integration tests for GitWorktreeManager & live Oracle PostgreSQL+pgvector."""

import subprocess
from pathlib import Path

import pytest

from aria.infrastructure.config.settings import get_settings
from aria.infrastructure.git import workspace_fs
from aria.infrastructure.git.worktree_manager import GitWorktreeManager
from aria.infrastructure.persistence.database import DatabaseManager
from aria.presentation.main import app


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=str(cwd), check=True, capture_output=True, text=True)


def test_git_worktree_isolation_diff_and_merge(tmp_path: Path) -> None:
    _git(tmp_path, "init")
    _git(tmp_path, "config", "user.email", "aria@test.local")
    _git(tmp_path, "config", "user.name", "ARIA Test")
    readme = tmp_path / "README.md"
    readme.write_text("# Hello\n", encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "init")

    mgr = GitWorktreeManager()
    session = mgr.create_worktree("msn-wt-1", "test-ws", tmp_path)
    assert session.worktree_path.exists()
    assert session.worktree_path != tmp_path

    # Edit file + add untracked file inside isolated worktree only
    (session.worktree_path / "README.md").write_text("# Hello ARIA\n", encoding="utf-8")
    (session.worktree_path / "new_file.py").write_text("print('ok')\n", encoding="utf-8")

    # Main repo must remain completely clean!
    assert readme.read_text(encoding="utf-8") == "# Hello\n"
    assert not (tmp_path / "new_file.py").exists()

    changed = mgr.list_changed_files(session.worktree_path)
    paths = {c.path for c in changed}
    assert {"README.md", "new_file.py"}.issubset(paths)

    pair = mgr.get_diff_pair(session.worktree_path, "README.md")
    assert pair.original == "# Hello\n"
    assert pair.modified == "# Hello ARIA\n"

    merged = mgr.merge_worktree(session, "feat: test worktree merge")
    assert merged["merged"] is True
    assert readme.read_text(encoding="utf-8") == "# Hello ARIA\n"
    assert (tmp_path / "new_file.py").exists()


@pytest.mark.requires_postgres
@pytest.mark.asyncio
async def test_postgres_pgvector_lifespan_roundtrip() -> None:
    settings = get_settings()
    db = DatabaseManager(settings)
    pool = await db.startup()
    assert pool is not None
    await db.shutdown()


def test_fastapi_app_mounts_routes() -> None:
    paths = set(app.openapi()["paths"].keys())
    assert "/health" in paths
    assert "/api/missions" in paths
    assert "/api/workspaces" in paths
    assert "/api/agents/fleet" in paths
    assert "/api/voice/synthesize" in paths
    assert "/api/workspaces/{workspace_id}/fs/create" in paths
    assert "/api/workspaces/{workspace_id}/fs/rename" in paths


@pytest.mark.asyncio
async def test_live_event_bus_skips_db_for_message_delta() -> None:
    from unittest.mock import AsyncMock

    from aria.domain.events import DomainEvent, EventKind
    from aria.presentation.container import LiveEventBus

    fake_repo = AsyncMock()
    bus = LiveEventBus(fake_repo)
    await bus.publish(DomainEvent(mission_id="m1", kind=EventKind.MESSAGE_DELTA, payload={"text": "hi"}))
    fake_repo.append_event.assert_not_awaited()
    await bus.publish(DomainEvent(mission_id="m1", kind=EventKind.THOUGHT_DELTA, payload={"text": "hmm"}))
    fake_repo.append_event.assert_awaited_once()


def test_lazy_workspace_tree_create_and_rename(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# Hi\n", encoding="utf-8")

    root_nodes = workspace_fs.list_workspace_children(tmp_path)
    assert [(n["name"], n["is_dir"], n["has_children"]) for n in root_nodes] == [
        ("src", True, True),
        ("README.md", False, False),
    ]

    nested = workspace_fs.list_workspace_children(tmp_path, "src")
    assert [n["path"] for n in nested] == ["src/main.py"]

    created = workspace_fs.create_workspace_entry(tmp_path, "src/utils.py", is_dir=False)
    assert created["path"] == "src/utils.py"
    renamed = workspace_fs.rename_workspace_entry(tmp_path, "src/utils.py", "src/helpers.py")
    assert renamed["path"] == "src/helpers.py"
    assert (tmp_path / "src" / "helpers.py").is_file()

    with pytest.raises(PermissionError):
        workspace_fs.list_workspace_children(tmp_path, "../../Windows")
