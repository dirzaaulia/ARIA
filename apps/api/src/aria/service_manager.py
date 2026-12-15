"""Cross-platform background auto-start service installer (macOS LaunchAgent / Windows / Linux)."""

import contextlib
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

MACOS_LABEL = "com.aria.local-runner"
LINUX_UNIT = "aria-runner.service"


def _resolve_aria_cmd() -> list[str]:
    if hit := shutil.which("aria"):
        return [hit]
    return [sys.executable, "-m", "aria.cli"]


def service_file_path(platform: str | None = None, home: Path | None = None) -> Path:
    plat = platform or sys.platform
    root = home or Path.home()
    if plat == "darwin":
        return root / "Library" / "LaunchAgents" / f"{MACOS_LABEL}.plist"
    if plat == "win32":
        appdata = Path(os.environ.get("APPDATA", str(root / "AppData" / "Roaming")))
        startup_dir = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
        return startup_dir / "aria-local-runner.cmd"
    return root / ".config" / "systemd" / "user" / LINUX_UNIT


def is_service_installed(platform: str | None = None, home: Path | None = None) -> bool:
    return service_file_path(platform=platform, home=home).is_file()


def _macos_plist_bytes(args: list[str], home: Path) -> bytes:
    log_path = str(home / ".aria" / "runner.log")
    path_env = (
        f"/opt/homebrew/bin:/usr/local/bin:{home / '.local' / 'bin'}:"
        f"{home / '.agy' / 'bin'}:{home / 'Library' / 'Android' / 'sdk' / 'platform-tools'}:"
        "/usr/bin:/bin:/usr/sbin:/sbin"
    )
    payload = {
        "Label": MACOS_LABEL,
        "ProgramArguments": args,
        "RunAtLoad": True,
        "KeepAlive": True,
        "StandardOutPath": log_path,
        "StandardErrorPath": log_path,
        "EnvironmentVariables": {"PATH": path_env, "HOME": str(home)},
    }
    return plistlib.dumps(payload)


def _win_cmd_text(args: list[str]) -> str:
    exe = args[0].replace("'", "''")
    ps_args = ", ".join(f"'{a.replace(chr(39), chr(39) * 2)}'" for a in args[1:])
    arg_part = f" -ArgumentList @({ps_args})" if ps_args else ""
    return (
        "@echo off\r\n"
        f"powershell -NoProfile -WindowStyle Hidden -Command "
        f"\"Start-Process -FilePath '{exe}'{arg_part} -WindowStyle Hidden\"\r\n"
    )


def _linux_unit_text(args: list[str]) -> str:
    cmd = " ".join(f'"{a}"' if " " in a else a for a in args)
    return (
        "[Unit]\nDescription=A.R.I.A. Local Runner\nAfter=network-online.target\n\n"
        f"[Service]\nExecStart={cmd}\nRestart=on-failure\nRestartSec=3\n\n"
        "[Install]\nWantedBy=default.target\n"
    )


def install_background_service(
    *,
    work_mode: bool = True,
    strict_offline: bool = False,
    port: int = 8765,
    web_url: str = "https://aria.dirzaaulia.com",
    platform: str | None = None,
    home: Path | None = None,
    activate: bool = True,
) -> Path:
    plat = platform or sys.platform
    root = home or Path.home()
    (root / ".aria").mkdir(parents=True, exist_ok=True)
    target = service_file_path(platform=plat, home=root)
    target.parent.mkdir(parents=True, exist_ok=True)

    mode_flag = "--strict-offline" if strict_offline else ("--work" if work_mode else "--personal")
    args = [*_resolve_aria_cmd(), "start", mode_flag, "--port", str(port), "--web-url", web_url]

    if plat == "darwin":
        target.write_bytes(_macos_plist_bytes(args, root))
        if activate:
            with contextlib.suppress(Exception):
                subprocess.run(["launchctl", "unload", str(target)], capture_output=True, check=False)
                subprocess.run(["launchctl", "load", "-w", str(target)], capture_output=True, check=False)
    elif plat == "win32":
        target.write_text(_win_cmd_text(args), encoding="utf-8")
    else:
        target.write_text(_linux_unit_text(args), encoding="utf-8")
        if activate:
            with contextlib.suppress(Exception):
                subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True, check=False)
                subprocess.run(
                    ["systemctl", "--user", "enable", "--now", LINUX_UNIT],
                    capture_output=True,
                    check=False,
                )
    return target


def uninstall_background_service(
    *, platform: str | None = None, home: Path | None = None, activate: bool = True
) -> bool:
    plat = platform or sys.platform
    target = service_file_path(platform=plat, home=home)
    existed = target.is_file()
    if plat == "darwin" and activate and existed:
        with contextlib.suppress(Exception):
            subprocess.run(["launchctl", "unload", "-w", str(target)], capture_output=True, check=False)
    elif plat not in ("darwin", "win32") and activate and existed:
        with contextlib.suppress(Exception):
            subprocess.run(
                ["systemctl", "--user", "disable", "--now", LINUX_UNIT], capture_output=True, check=False
            )
    if existed:
        target.unlink(missing_ok=True)
    return existed
