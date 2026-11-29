"""Unit tests for Android CLI/Studio safety policy, Android tools & Monorepo verifier."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from aria.domain.android_policy import evaluate_android_command
from aria.domain.policies import SafetyPolicyEngine
from aria.infrastructure.android.android_toolkit import AndroidAndStackVerifier
from aria.infrastructure.android.stack_checks import discover_project_targets, parse_gradle_modules
from aria.infrastructure.tools import android_tools


def test_android_policy_dev_loop_vs_destructive_hitl() -> None:
    safe_cmds = (
        "android info",
        "android studio check",
        "android studio analyze-file app/src/MainActivity.kt",
        "android run --debug",
        "android emulator start Pixel_8",
        "./gradlew testDebugUnitTest --no-daemon",
        "adb -s emulator-5554 logcat -d -t 50",
    )
    for cmd in safe_cmds:
        dec = evaluate_android_command(cmd)
        assert dec is not None and dec.allowed is True and dec.requires_approval is False, cmd
        acp_dec = SafetyPolicyEngine.evaluate_acp_tool("execute", command=cmd)
        assert acp_dec.requires_approval is False, cmd

    risky_cmds = (
        "adb uninstall com.example.app",
        "adb shell rm -f /sdcard/test.txt",
        "android emulator remove Pixel_8",
        "android sdk remove platforms/android-34",
        "./gradlew publishRelease",
    )
    for cmd in risky_cmds:
        acp_dec = SafetyPolicyEngine.evaluate_acp_tool("execute", command=cmd)
        assert acp_dec.allowed is True and acp_dec.requires_approval is True, cmd


@pytest.mark.asyncio
async def test_android_tools_execution_mocked(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    seen_cmds: list[tuple[str, ...]] = []

    class _FakeProc:
        returncode = 0

        async def communicate(self) -> tuple[bytes, bytes]:
            return (b"Android Studio OK", b"")

        def kill(self) -> None:
            return None

    async def fake_exec(*cmd: str, **kwargs: Any) -> _FakeProc:
        seen_cmds.append(cmd)
        return _FakeProc()

    monkeypatch.setattr(android_tools, "resolve_android_cli", lambda: "android")
    monkeypatch.setattr(android_tools, "resolve_adb_cli", lambda: "adb")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    (tmp_path / "Main.kt").write_text("class Main", encoding="utf-8")

    async def _allow(_req: Any) -> bool:
        return True

    out1 = await android_tools.execute_android_tool(
        "android_studio", {"action": "analyze-file", "file_path": "Main.kt"}, tmp_path, "m1", _allow
    )
    assert "Android Studio OK" in out1
    assert seen_cmds[0][:3] == ("android", "studio", "analyze-file")

    await android_tools.execute_android_tool(
        "android_docs", {"action": "search", "target": "Navigation3"}, tmp_path, "m1", _allow
    )
    assert seen_cmds[1] == ("android", "docs", "search", "Navigation3")

    await android_tools.execute_android_tool("adb_logcat", {"lines": 40}, tmp_path, "m1", _allow)
    assert seen_cmds[2] == ("adb", "logcat", "-d", "-t", "40")


def test_monorepo_detection_and_gradle_module_parsing(tmp_path: Path) -> None:
    (tmp_path / "apps" / "api").mkdir(parents=True)
    (tmp_path / "apps" / "api" / "pyproject.toml").write_text("[project]\nname='api'\n", encoding="utf-8")
    (tmp_path / "apps" / "web").mkdir(parents=True)
    (tmp_path / "apps" / "web" / "tsconfig.json").write_text("{}", encoding="utf-8")

    verifier = AndroidAndStackVerifier()
    assert verifier.detect_stack(tmp_path) == "monorepo"
    targets = discover_project_targets(tmp_path)
    assert [st for st, _ in targets] == ["python", "typescript"]

    gradle_dir = tmp_path / "android_app"
    gradle_dir.mkdir()
    (gradle_dir / "settings.gradle.kts").write_text('include(":app", ":core:network")', encoding="utf-8")
    assert parse_gradle_modules(gradle_dir) == [":app", ":core:network"]
