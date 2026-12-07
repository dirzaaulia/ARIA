"""Tests for native OS folder picker, GitHub auto-connect, and REST PR fallback routes."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from aria.infrastructure.config.settings import Settings
from aria.infrastructure.git import native_picker
from aria.presentation.main import create_app
from aria.presentation.routers import github_pr, github_repos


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
        with (
            patch.dict(native_picker.os.environ, {"GITHUB_TOKEN": "", "ARIA_GITHUB_TOKEN": ""}, clear=False),
            patch.object(github_repos, "_read_gh_cli_token", return_value=""),
        ):
            r_repos = client.get("/api/github/repos")
            assert r_repos.status_code == 200
            assert r_repos.json() == {"connected": False, "username": "", "repos": []}

        picked = {"supported": True, "cancelled": False, "path": "/tmp/ws"}
        with patch.object(native_picker, "pick_native_folder", return_value=picked):
            r_pick = client.post("/api/workspaces/pick-folder")
            assert r_pick.status_code == 200
            assert r_pick.json()["path"] == "/tmp/ws"


def test_resolve_github_token_falls_back_to_gh_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    def _fake_which(_cmd: str) -> str:
        return "/usr/bin/gh"

    def _fake_run(*_a: Any, **_kw: Any) -> SimpleNamespace:
        return SimpleNamespace(returncode=0, stdout="gho_cli_auto_token\n")

    monkeypatch.delenv("ARIA_GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    github_repos.clear_gh_cli_cache()
    monkeypatch.setattr(github_repos.shutil, "which", _fake_which)
    monkeypatch.setattr(github_repos.subprocess, "run", _fake_run)
    fake_c: Any = SimpleNamespace(settings=Settings(github_token=""))
    assert github_repos.resolve_github_token(fake_c) == "gho_cli_auto_token"


@pytest.mark.asyncio
async def test_github_pr_rest_api_fallback_without_gh_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_exec(_cwd: Path, *cmd: str) -> tuple[int, str]:
        if cmd[:3] == ("git", "remote", "get-url"):
            return 0, "https://github.com/dirzaaulia/ARIA.git"
        return 0, "ok"

    class _FakeResp:
        def __init__(self, code: int, data: dict[str, Any]) -> None:
            self.status_code = code
            self._data = data
            self.text = ""

        def json(self) -> dict[str, Any]:
            return self._data

    class _FakeClient:
        def __init__(self, **_kw: Any) -> None:
            pass

        async def __aenter__(self) -> "_FakeClient":
            return self

        async def __aexit__(self, *_a: Any) -> None:
            return None

        async def get(self, url: str) -> _FakeResp:
            assert url == "https://api.github.com/repos/dirzaaulia/ARIA"
            return _FakeResp(200, {"default_branch": "master"})

        async def post(self, url: str, json: dict[str, Any]) -> _FakeResp:
            assert url == "https://api.github.com/repos/dirzaaulia/ARIA/pulls"
            assert json["head"] == "feat/test-branch"
            assert json["base"] == "master"
            return _FakeResp(201, {"html_url": "https://github.com/dirzaaulia/ARIA/pull/99"})

    def _no_gh(_cmd: str) -> None:
        return None

    async def _get_conv(_cid: str) -> Any:
        return conv

    monkeypatch.setattr(github_pr, "_exec", fake_exec)
    monkeypatch.setattr(github_pr.shutil, "which", _no_gh)
    monkeypatch.setattr(httpx, "AsyncClient", _FakeClient)

    conv = SimpleNamespace(worktree_path=str(tmp_path), worktree_branch="feat/test-branch", title="PR Test")
    req: Any = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                container=SimpleNamespace(
                    settings=Settings(github_token="ghp_test_rest"),
                    conversation_repo=SimpleNamespace(get_conversation=_get_conv),
                )
            )
        )
    )
    res = await github_pr.create_github_pr("conv-1", github_pr.CreatePRRequest(), req)
    assert res["created"] is True
    assert res["pr_url"] == "https://github.com/dirzaaulia/ARIA/pull/99"
