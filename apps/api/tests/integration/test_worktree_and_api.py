"""Integration tests for GitWorktreeManager & live Oracle PostgreSQL+pgvector."""

import subprocess
from pathlib import Path

import pytest

from aria.infrastructure.config.settings import get_settings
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
