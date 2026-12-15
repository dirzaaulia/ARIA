"""HTTP behaviour of the workspace and mission routers against a real app + SQLite."""

import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from aria.domain.entities import ExecutionMode, Mission
from aria.domain.events import DomainEvent, EventKind
from aria.infrastructure.config.settings import Settings
from aria.presentation.main import create_app


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    cfg = Settings(
        database_url=f"sqlite:///{(tmp_path / 'r.db').as_posix()}",
        api_token="",
        require_auth_on_remote=False,
        allowed_workspace_roots=str(tmp_path / "ws"),
    )
    with TestClient(create_app(cfg)) as c:
        yield c


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "ws" / "demo"
    root.mkdir(parents=True)
    for cmd in (
        ["init", "-b", "main"],
        ["config", "user.email", "t@example.test"],
        ["config", "user.name", "t"],
        ["commit", "--allow-empty", "-m", "init"],
    ):
        subprocess.run(["git", *cmd], cwd=root, check=True, capture_output=True)
    return root


def test_workspace_lifecycle_files_and_guards(client: TestClient, tmp_path: Path) -> None:
    root = _repo(tmp_path)
    outside = client.post("/api/workspaces", json={"name": "x", "path": str(tmp_path)})
    assert outside.status_code == 403
    missing = client.post("/api/workspaces", json={"name": "x", "path": str(root / "nope")})
    assert missing.status_code == 400

    reg = client.post("/api/workspaces", json={"name": "Demo App", "path": str(root)})
    assert reg.status_code == 200
    assert [w["id"] for w in client.get("/api/workspaces").json() if w["id"] == "demo-app"]
    base = "/api/workspaces/demo-app"

    assert client.post(f"{base}/fs/create", json={"path": "a.txt"}).status_code == 200
    assert client.post(f"{base}/fs/create", json={"path": "a.txt"}).status_code == 409
    saved = client.post(f"{base}/file", json={"file_path": "a.txt", "content": "hello"})
    assert saved.json()["saved"] is True
    assert client.get(f"{base}/file", params={"file_path": "a.txt"}).json()["content"] == "hello"
    renamed = client.post(f"{base}/fs/rename", json={"old_path": "a.txt", "new_path": "b.txt"})
    assert renamed.status_code == 200
    assert client.get(f"{base}/file", params={"file_path": "a.txt"}).status_code == 404
    assert client.get(f"{base}/file", params={"file_path": "../../r.db"}).status_code == 403
    traversal = client.post(f"{base}/file", json={"file_path": "../evil", "content": "x"})
    assert traversal.status_code == 403
    assert any("b.txt" in str(e) for e in client.get(f"{base}/tree").json())
    diffs = client.get(f"{base}/diffs").json()
    assert [f["path"] for f in diffs["files"]] == ["b.txt"]

    assert client.delete(base).json() == {"deleted": True}
    assert client.delete(base).status_code == 404
    assert client.get(f"{base}/tree").status_code == 404
    assert client.get(f"{base}/diffs").status_code == 404


def test_memory_save_and_search(client: TestClient, tmp_path: Path) -> None:
    client.post("/api/workspaces", json={"name": "demo", "path": str(_repo(tmp_path))})
    body = {"workspace_id": "demo", "title": "Gradle cache", "content": "Use configuration cache"}
    assert client.post("/api/workspaces/memory", json=body).status_code == 200
    hits = client.get("/api/workspaces/demo/memory", params={"q": "Gradle"}).json()
    assert [h["title"] for h in hits] == ["Gradle cache"]


def test_mission_routes_reject_unknown_ids(client: TestClient) -> None:
    assert client.get("/api/missions").json() == []
    dispatch = client.post("/api/missions", json={"workspace_id": "none", "objective": "do it"})
    assert dispatch.status_code == 404
    assert client.get("/api/missions/none/events").json() == []
    assert client.get("/api/missions/none/diffs").status_code == 404
    assert client.post("/api/missions/none/merge", json={"commit_message": "msg"}).status_code == 404
    assert client.post("/api/missions/none/discard").status_code == 404
    assert client.post("/api/missions/none/cancel").status_code == 404


def test_mission_history_dispatch_and_worktree_actions(client: TestClient, tmp_path: Path) -> None:
    root = _repo(tmp_path)
    client.post("/api/workspaces", json={"name": "demo", "path": str(root)})
    c: Any = client.app.state.container  # type: ignore[attr-defined]
    mission = Mission(
        id="m1",
        workspace_id="demo",
        objective="ship it",
        mode=ExecutionMode("direct"),
        worktree_path=str(root),
    )
    event = DomainEvent(mission_id="m1", kind=next(iter(EventKind)), payload={"n": 1})
    assert client.portal is not None
    client.portal.call(c.mission_repo.create_mission, mission)
    client.portal.call(c.mission_repo.append_event, event)

    assert [m["id"] for m in client.get("/api/missions").json()] == ["m1"]
    assert client.get("/api/missions/m1/events").json()[0]["payload"] == {"n": 1}
    (root / "new.txt").write_text("x", encoding="utf-8")
    diffs = client.get("/api/missions/m1/diffs").json()
    assert diffs["active_diff"]["file_path"] == "new.txt"

    c.mission_service.dispatch_mission = AsyncMock(return_value=mission)
    c.worktrees.merge_worktree = MagicMock(return_value={"merged": True})
    c.worktrees.discard_worktree = MagicMock()
    sent = client.post("/api/missions", json={"workspace_id": "demo", "objective": "ship it"})
    assert sent.json()["id"] == "m1"
    merged = client.post("/api/missions/m1/merge", json={"commit_message": "msg"})
    assert merged.json() == {"merged": True}
    assert client.post("/api/missions/m1/discard").json()["discarded"] is True
    c.worktrees.discard_worktree.assert_called_once()
