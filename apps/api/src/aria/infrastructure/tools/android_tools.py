"""First-class Android CLI, Android Studio & ADB structured tools."""

import asyncio
import shutil
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from aria.domain.agent_tools import ToolSpec
from aria.domain.android_policy import evaluate_android_command
from aria.domain.entities import ApprovalRequest
from aria.domain.ports import ApprovalCallback
from aria.infrastructure.tools.workspace_tools import resolve_in_worktree

_STUDIO_ACTIONS = {
    "check",
    "analyze-file",
    "find-declaration",
    "find-usages",
    "render-compose-preview",
    "version-lookup",
    "open-file",
}

ANDROID_TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec("android_info", "Inspect local Android SDK, devices, and environment info.", {
        "type": "object", "properties": {"fields": {"type": "string", "default": ""}},
    }, read_only=True),
    ToolSpec("android_describe", "Describe Gradle/Android project structure, build targets & APK outputs.", {
        "type": "object", "properties": {"project_dir": {"type": "string", "default": "."}},
    }, read_only=True),
    ToolSpec("android_docs", "Search or fetch official Google Android Developer documentation.", {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["search", "fetch"], "default": "search"},
            "target": {"type": "string"},
        },
        "required": ["target"],
    }, read_only=True),
    ToolSpec("android_studio", "Run official `android studio` IDE commands.", {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": sorted(_STUDIO_ACTIONS)},
            "file_path": {"type": "string", "default": ""},
            "symbol": {"type": "string", "default": ""},
            "composable": {"type": "string", "default": ""},
            "artifacts": {"type": "array", "items": {"type": "string"}, "default": []},
            "project": {"type": "string", "default": ""},
        },
        "required": ["action"],
    }, read_only=True),
    ToolSpec("android_emulator", "List, start, or stop Android Virtual Devices (AVDs).", {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["list", "start", "stop"], "default": "list"},
            "avd_name": {"type": "string", "default": ""},
        },
        "required": ["action"],
    }, read_only=False),
    ToolSpec("android_run", "Build, delta-install, and launch Android app on device/emulator.", {
        "type": "object",
        "properties": {
            "device": {"type": "string", "default": ""},
            "activity": {"type": "string", "default": ""},
            "debug": {"type": "boolean", "default": False},
        },
    }, read_only=False),
    ToolSpec("android_ui_inspect", "Capture Android UI layout JSON tree or annotated screen PNG.", {
        "type": "object",
        "properties": {
            "mode": {"type": "string", "enum": ["layout", "screenshot"], "default": "layout"},
            "device": {"type": "string", "default": ""},
            "flat": {"type": "boolean", "default": False},
        },
    }, read_only=True),
    ToolSpec("adb_logcat", "Dump recent bounded ADB logcat lines from connected device.", {
        "type": "object",
        "properties": {
            "device": {"type": "string", "default": ""},
            "filter_spec": {"type": "string", "default": ""},
            "lines": {"type": "integer", "default": 80},
        },
    }, read_only=True),
)


def resolve_android_cli() -> str | None:
    if hit := shutil.which("android"):
        return hit
    candidates = (
        [Path.home() / "AppData/Local/Microsoft/WinGet/Links/android.exe"]
        if sys.platform == "win32"
        else [Path.home() / ".local/bin/android", Path("/opt/homebrew/bin/android")]
    )
    for c in candidates:
        if c.exists():
            return str(c)
    return None


def resolve_adb_cli() -> str | None:
    if hit := shutil.which("adb"):
        return hit
    candidates = (
        [Path.home() / "AppData/Local/Android/Sdk/platform-tools/adb.exe"]
        if sys.platform == "win32"
        else [
            Path.home() / "Library/Android/sdk/platform-tools/adb",
            Path.home() / "Android/Sdk/platform-tools/adb",
        ]
    )
    for c in candidates:
        if c.exists():
            return str(c)
    return None


async def _run_bin(cmd: list[str], cwd: Path, timeout_s: float = 90.0) -> str:
    proc = await asyncio.create_subprocess_exec(
        *cmd, cwd=str(cwd), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
    except TimeoutError:
        proc.kill()
        return f"Command timed out after {timeout_s}s: {' '.join(cmd)}"
    return f"exit_code={proc.returncode}\n{out.decode(errors='ignore').strip()}"


def _build_studio_cmd(bin_path: str, args: dict[str, Any], cwd: Path) -> list[str]:
    action = str(args["action"]).strip()
    if action not in _STUDIO_ACTIONS:
        raise ValueError(f"Unsupported android studio action: {action}")
    cmd = [bin_path, "studio", action]
    if proj := str(args.get("project", "")).strip():
        cmd.append(f"--project={proj}")
    if action in ("analyze-file", "open-file"):
        target = resolve_in_worktree(cwd, str(args.get("file_path") or "."))
        cmd.append(str(target))
    elif action in ("find-declaration", "find-usages"):
        if ctx := str(args.get("file_path", "")).strip():
            cmd.append(f"--context-file={resolve_in_worktree(cwd, ctx)}")
        cmd.append(str(args.get("symbol", "")))
    elif action == "render-compose-preview":
        out_dir = resolve_in_worktree(cwd, ".aria-artifacts")
        out_dir.mkdir(parents=True, exist_ok=True)
        out_png = out_dir / f"compose_{int(time.time())}.png"
        target = resolve_in_worktree(cwd, str(args.get("file_path", "")))
        cmd.extend(
            [
                f"--output-image-file={out_png}",
                "--print-semantics",
                str(target),
                str(args.get("composable", "")),
            ]
        )
    elif action == "version-lookup":
        cmd.extend([str(a) for a in (args.get("artifacts") or [])])
    return cmd


async def execute_android_tool(
    name: str, args: dict[str, Any], cwd: Path, mission_id: str, on_permission: ApprovalCallback
) -> str:
    if name == "adb_logcat":
        adb = resolve_adb_cli()
        if not adb:
            return "adb binary not found on PATH or standard Android SDK locations."
        cmd = [adb]
        if dev := str(args.get("device", "")).strip():
            cmd.extend(["-s", dev])
        lines = max(10, min(int(args.get("lines", 80)), 300))
        cmd.extend(["logcat", "-d", "-t", str(lines)])
        if filt := str(args.get("filter_spec", "")).strip():
            cmd.append(filt)
        return await _run_bin(cmd, cwd, timeout_s=30.0)

    cli = resolve_android_cli()
    if not cli:
        return "Official `android` CLI not found on PATH."
    if name == "android_info":
        cmd = [cli, "info"] + ([str(args["fields"]).strip()] if args.get("fields") else [])
    elif name == "android_describe":
        proj_dir = resolve_in_worktree(cwd, str(args.get("project_dir", ".")))
        cmd = [cli, "describe", f"--project_dir={proj_dir}"]
    elif name == "android_docs":
        act = "fetch" if args.get("action") == "fetch" else "search"
        cmd = [cli, "docs", act, str(args["target"])]
    elif name == "android_studio":
        cmd = _build_studio_cmd(cli, args, cwd)
    elif name == "android_emulator":
        act = str(args.get("action", "list"))
        cmd = [cli, "emulator", act]
        if avd := str(args.get("avd_name", "")).strip():
            cmd.append(avd)
    elif name == "android_run":
        cmd = [cli, "run"]
        if dev := str(args.get("device", "")).strip():
            cmd.append(f"--device={dev}")
        if act_name := str(args.get("activity", "")).strip():
            cmd.append(f"--activity={act_name}")
        if args.get("debug"):
            cmd.append("--debug")
    elif name == "android_ui_inspect":
        mode = str(args.get("mode", "layout"))
        dev = str(args.get("device", "")).strip()
        if mode == "screenshot":
            out_dir = resolve_in_worktree(cwd, ".aria-artifacts")
            out_dir.mkdir(parents=True, exist_ok=True)
            out_png = out_dir / f"screen_{int(time.time())}.png"
            cmd = [cli, "screen", "capture", "-a", f"--output={out_png}"] + (
                [f"--device={dev}"] if dev else []
            )
        else:
            cmd = (
                [cli, "layout", "--pretty"]
                + (["--flat"] if args.get("flat") else [])
                + ([f"--device={dev}"] if dev else [])
            )
    else:
        raise ValueError(f"Unknown Android tool: {name}")

    dec = evaluate_android_command(" ".join(["android", *cmd[1:]]))
    if dec and dec.requires_approval:
        ok = await on_permission(
            ApprovalRequest(
                id=uuid.uuid4().hex[:12], mission_id=mission_id, action_type="android_cli_permission",
                title=f"Allow: {' '.join(cmd[1:4])}", details={"command": cmd, "reason": dec.reason},
                risk_level=dec.risk_level,
            )
        )
        if not ok:
            raise PermissionError(f"User rejected Android command: {dec.reason}")
    out = await _run_bin(cmd, cwd, timeout_s=120.0)
    for flag in cmd:
        if flag.startswith(("--output-image-file=", "--output=")):
            art = Path(flag.split("=", 1)[1])
            if art.is_file():
                out = f"{out}\nARTIFACT_FILE:{art.name}"
    return out
