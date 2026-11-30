"""Unit tests for automated GET /api/system/diagnose & cross-platform auto-start service."""

import plistlib
from pathlib import Path

from fastapi.testclient import TestClient

from aria.infrastructure.config.settings import Settings
from aria.presentation.main import create_app
from aria.service_manager import (
    install_background_service,
    is_service_installed,
    uninstall_background_service,
)


def test_system_diagnose_endpoint_and_health_metadata(tmp_path: Path) -> None:
    cfg = Settings(
        database_url=f"sqlite:///{(tmp_path / 'diag.db').as_posix()}",
        work_privacy_mode=True,
        api_token="diag-secret",
        auto_qualify_enabled=False,
    )
    app = create_app(cfg)
    with TestClient(app) as client:
        h = client.get("/health")
        assert h.status_code == 200
        h_json = h.json()
        assert h_json["work_privacy_mode"] is True
        assert "os" in h_json

        assert client.get("/api/system/diagnose").status_code == 401
        res = client.get("/api/system/diagnose", headers={"Authorization": "Bearer diag-secret"})
        assert res.status_code == 200
        body = res.json()
        assert body["work_privacy_mode"] is True
        assert body["database"]["backend"] == "sqlite"
        assert body["database"]["ok"] is True
        assert body["ready_score"] >= 35
        ids = {c["id"] for c in body["checks"]}
        assert {"database", "git", "agy", "ollama", "llm_fallback", "android_cli", "android_studio"} <= ids


def test_background_service_install_and_uninstall_darwin_and_windows(tmp_path: Path) -> None:
    plist_path = install_background_service(
        work_mode=True,
        port=8765,
        platform="darwin",
        home=tmp_path,
        activate=False,
    )
    assert plist_path.is_file()
    assert is_service_installed(platform="darwin", home=tmp_path) is True
    loaded = plistlib.loads(plist_path.read_bytes())
    assert loaded["Label"] == "com.aria.local-runner"
    assert loaded["RunAtLoad"] is True
    assert "--work" in loaded["ProgramArguments"]
    assert uninstall_background_service(platform="darwin", home=tmp_path, activate=False) is True
    assert not plist_path.exists()

    cmd_path = install_background_service(
        work_mode=False,
        port=8765,
        platform="win32",
        home=tmp_path,
        activate=False,
    )
    assert cmd_path.is_file()
    assert "--personal" in cmd_path.read_text(encoding="utf-8")
    assert uninstall_background_service(platform="win32", home=tmp_path, activate=False) is True
    assert not cmd_path.exists()
