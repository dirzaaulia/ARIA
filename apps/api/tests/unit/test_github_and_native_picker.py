"""Tests for native OS folder picker and GitHub PAT repo listing routes."""

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from aria.infrastructure.config.settings import Settings
from aria.infrastructure.git import native_picker
from aria.presentation.main import create_app


def test_native_picker_headless_linux_and_darwin_mock(monkeypatch: object) -> None:
    with (
        patch.object(native_picker.sys, "platform", "linux"),
        patch.dict(native_picker.os.environ, {}, clear=True),
    ):
        res = native_picker.pick_native_folder()
        assert res["supported"] is False
        assert res["path"] is None


def test_github_repos_unconnected_and_pick_folder_endpoint(tmp_path: Path) -> None:
    db_path = tmp_path / "gh.db"
    cfg = Settings(
        database_url=f"sqlite:///{db_path.as_posix()}",
        api_token="",
        require_auth_on_remote=False,
        github_token="",
    )
    app = create_app(cfg)
    with TestClient(app) as client:
        with patch.dict(native_picker.os.environ, {"GITHUB_TOKEN": ""}, clear=False):
            r_repos = client.get("/api/github/repos")
            assert r_repos.status_code == 200
            assert r_repos.json() == {"connected": False, "username": "", "repos": []}

        picked = {"supported": True, "cancelled": False, "path": "/tmp/ws"}
        with patch.object(native_picker, "pick_native_folder", return_value=picked):
            r_pick = client.post("/api/workspaces/pick-folder")
            assert r_pick.status_code == 200
            assert r_pick.json()["path"] == "/tmp/ws"
