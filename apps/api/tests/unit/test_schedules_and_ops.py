"""Tests for scheduled missions cron, Wireless ADB validation, and SSRF-safe browser_inspect."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aria.domain.schedule import compute_next_run
from aria.infrastructure.config.settings import Settings
from aria.infrastructure.tools.browser_tools import execute_browser_tool
from aria.presentation.main import create_app


def test_compute_next_run_cron() -> None:
    ref = datetime(2026, 12, 4, 7, 50, tzinfo=UTC)
    nxt_daily = compute_next_run("0 8 * * *", after=ref)
    assert nxt_daily == datetime(2026, 12, 4, 8, 0, tzinfo=UTC)

    nxt_step = compute_next_run("*/15 * * * *", after=ref)
    assert nxt_step == datetime(2026, 12, 4, 8, 0, tzinfo=UTC)


@pytest.mark.asyncio
async def test_browser_inspect_blocks_ssrf_loopback(tmp_path: Path) -> None:
    with pytest.raises(PermissionError):
        await execute_browser_tool("browser_inspect", {"url": "http://127.0.0.1:8765/"}, tmp_path)


def test_schedules_crud_and_wireless_adb_validation(tmp_path: Path) -> None:
    db_path = tmp_path / "sched.db"
    cfg = Settings(
        database_url=f"sqlite:///{db_path.as_posix()}",
        api_token="",
        require_auth_on_remote=False,
    )
    app = create_app(cfg)
    with TestClient(app) as client:
        r_bad = client.post(
            "/api/android/wireless/pair",
            json={"host_port": "bad host;", "pairing_code": "123"},
        )
        assert r_bad.status_code == 400

        r_create = client.post(
            "/api/schedules",
            json={
                "name": "Morning Audit",
                "workspace_id": "ws-1",
                "prompt": "Audit repo",
                "cron_expr": "0 8 * * *",
            },
        )
        assert r_create.status_code == 200
        sid = r_create.json()["id"]
        assert r_create.json()["enabled"] is True

        r_tog = client.post(f"/api/schedules/{sid}/toggle")
        assert r_tog.status_code == 200
        assert r_tog.json()["enabled"] is False

        r_del = client.delete(f"/api/schedules/{sid}")
        assert r_del.status_code == 200
