"""Zero-clone standalone CLI (`aria start --work`, `aria login`, `aria doctor`)."""

import argparse
import asyncio
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn

from aria.doctor import run_doctor
from aria.infrastructure.acp.antigravity_adapter import resolve_agy_binary
from aria.infrastructure.config.settings import get_settings
from aria.service_manager import (
    install_background_service,
    is_service_installed,
    service_file_path,
    uninstall_background_service,
)


def _home_aria_dir() -> Path:
    d = Path.home() / ".aria"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _parse_env_file(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def ensure_local_env(aria_dir: Path | None = None) -> tuple[Path, str]:
    root = aria_dir or _home_aria_dir()
    root.mkdir(parents=True, exist_ok=True)
    env_file = root / "local.env"
    parsed = _parse_env_file(env_file)
    token = parsed.get("ARIA_API_TOKEN") or os.environ.get("ARIA_API_TOKEN", "")
    if not token:
        token = secrets.token_urlsafe(24)
        lines = [
            "# A.R.I.A. standalone local runner configuration (zero-clone mode)",
            f"ARIA_API_TOKEN={token}",
            "# Optional $0 keys (Ollama local is auto-detected at 127.0.0.1:11434):",
            "# GROQ_API_KEY=",
            "# SAMBANOVA_API_KEY=",
        ]
        existing = env_file.read_text(encoding="utf-8", errors="ignore") if env_file.is_file() else ""
        prefix = f"{existing.rstrip()}\n" if existing.strip() else ""
        env_file.write_text(prefix + "\n".join(lines) + "\n", encoding="utf-8")
        if sys.platform != "win32":
            os.chmod(env_file, 0o600)
    return env_file, token


def build_pair_url(web_url: str, port: int, token: str) -> str:
    base = web_url.rstrip("/")
    local = f"http://127.0.0.1:{port}"
    return f"{base}/#local={local}&token={token}" if token else f"{base}/#local={local}"


def _probe_tcp(host: str, port: int, timeout_s: float = 0.25) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout_s):
            return True
    except OSError:
        return False


def _configure_start_env(args: argparse.Namespace) -> tuple[str, str, int, str]:
    aria_dir = _home_aria_dir()
    env_file, token = ensure_local_env(aria_dir)
    for k, v in _parse_env_file(env_file).items():
        if v:
            os.environ.setdefault(k, v)
    os.environ["ARIA_API_TOKEN"] = token

    if getattr(args, "postgres_url", ""):
        os.environ["ARIA_DATABASE_URL"] = str(args.postgres_url)
    elif not os.environ.get("ARIA_DATABASE_URL"):
        os.environ["ARIA_DATABASE_URL"] = f"sqlite:///{(aria_dir / 'aria.db').as_posix()}"

    strict_mode = bool(getattr(args, "strict_offline", False))
    work_mode = strict_mode or not getattr(args, "personal", False)
    os.environ["ARIA_WORK_PRIVACY_MODE"] = "true" if work_mode else "false"
    if strict_mode:
        os.environ["ARIA_WORK_STRICT_LOCAL_ONLY"] = "true"
    elif getattr(args, "personal", False):
        os.environ["ARIA_WORK_STRICT_LOCAL_ONLY"] = "false"
    web_origin = str(getattr(args, "web_url", "https://aria.dirzaaulia.com")).rstrip("/")
    origins = ["http://127.0.0.1:3000", "http://localhost:3000", "https://aria.dirzaaulia.com", web_origin]
    existing_cors = [o.strip() for o in os.environ.get("ARIA_CORS_ORIGINS", "").split(",") if o.strip()]
    merged_cors = list(dict.fromkeys(origins + existing_cors))
    os.environ["ARIA_CORS_ORIGINS"] = ",".join(merged_cors)

    if not os.environ.get("ARIA_OLLAMA_BASE_URL") and _probe_tcp("127.0.0.1", 11434):
        os.environ["ARIA_OLLAMA_BASE_URL"] = "http://127.0.0.1:11434/v1"

    get_settings.cache_clear()
    port = int(getattr(args, "port", 8765))
    pair_url = build_pair_url(web_origin, port, token)
    return str(env_file), os.environ["ARIA_DATABASE_URL"], port, pair_url


def _cmd_start(args: argparse.Namespace) -> int:
    env_file, db_url, port, pair_url = _configure_start_env(args)
    work = os.environ["ARIA_WORK_PRIVACY_MODE"] == "true"
    strict = os.environ.get("ARIA_WORK_STRICT_LOCAL_ONLY") == "true"
    mode_lbl = (
        "WORK STRICT OFFLINE (Local Ollama / Corporate ONLY)"
        if (work and strict)
        else ("WORK SAFE (Privacy Enforced)" if work else "PERSONAL ($0 Full Pool)")
    )
    print("=== A.R.I.A. Local Runner (Zero-Clone Direct Mode) ===")
    print(f"  Mode     : {mode_lbl}")
    print(f"  Database : {db_url}")
    print(f"  Config   : {env_file}")
    print(f"  Local API: http://127.0.0.1:{port}")
    print(f"  Open UI  : {pair_url}")
    if os.environ.get("ARIA_OLLAMA_BASE_URL"):
        print(f"  Ollama   : {os.environ['ARIA_OLLAMA_BASE_URL']} (offline $0 fallback ready)")
    print("=======================================================")
    if getattr(args, "open", False):
        threading.Thread(
            target=lambda: (time.sleep(1.8), webbrowser.open(pair_url)),
            daemon=True,
        ).start()
    uvicorn.run("aria.presentation.main:app", host="127.0.0.1", port=port, log_level="info")
    return 0


def _cmd_login(args: argparse.Namespace) -> int:
    exe = resolve_agy_binary("")
    if exe is None:
        print("Official `agy` CLI not found on PATH or standard install directories.", file=sys.stderr)
        return 1
    app_dir = str(getattr(args, "app_data_dir", "antigravity-cli")).strip() or "antigravity-cli"
    return subprocess.call([str(exe), "acp", f"--app-data-dir={app_dir}", "--login"])


def _cmd_service(args: argparse.Namespace) -> int:
    action = str(args.svc_action)
    if action == "install":
        strict_mode = bool(getattr(args, "strict_offline", False))
        work_mode = strict_mode or not getattr(args, "personal", False)
        _, token = ensure_local_env()
        path = install_background_service(
            work_mode=work_mode,
            strict_offline=strict_mode,
            port=args.port,
            web_url=args.web_url,
        )
        print(f"[OK] Background service installed: {path}")
        print(f"Pair URL: {build_pair_url(args.web_url, args.port, token)}")
        return 0
    if action == "uninstall":
        removed = uninstall_background_service()
        print("Service removed." if removed else "No background service was installed.")
        return 0
    installed = is_service_installed()
    path = service_file_path()
    print(f"Service installed: {installed} ({path})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="aria", description="A.R.I.A. Standalone Local Runner CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_start = sub.add_parser("start", help="Start local A.R.I.A. runner on 127.0.0.1")
    mode_grp = p_start.add_mutually_exclusive_group()
    mode_grp.add_argument("--work", action="store_true", help="Enforce Work Privacy Mode (default)")
    mode_grp.add_argument("--strict-offline", action="store_true", help="Block cloud LLMs & ACP (local only)")
    mode_grp.add_argument("--personal", action="store_true", help="Allow full $0 Tier A/B pool")
    p_start.add_argument("--port", type=int, default=8765)
    p_start.add_argument("--web-url", default="https://aria.dirzaaulia.com")
    p_start.add_argument("--open", action="store_true", help="Open paired Web UI in default browser")
    p_start.add_argument("--postgres-url", default="", help="Optional PostgreSQL DSN instead of SQLite")

    p_svc = sub.add_parser("service", help="Install, uninstall, or inspect auto-start runner service")
    p_svc.add_argument("svc_action", choices=["install", "uninstall", "status"])
    svc_mode = p_svc.add_mutually_exclusive_group()
    svc_mode.add_argument("--work", action="store_true")
    svc_mode.add_argument("--strict-offline", action="store_true")
    svc_mode.add_argument("--personal", action="store_true")
    p_svc.add_argument("--port", type=int, default=8765)
    p_svc.add_argument("--web-url", default="https://aria.dirzaaulia.com")

    sub.add_parser("doctor", help="Check local CLI, database, and toolchain health")
    p_login = sub.add_parser("login", help="Sign in to an Antigravity ACP profile")
    p_login.add_argument("--app-data-dir", default="antigravity-cli")
    sub.add_parser("config", help="Print local config & database paths")

    args = parser.parse_args(argv)
    if args.cmd == "start":
        return _cmd_start(args)
    if args.cmd == "service":
        return _cmd_service(args)
    if args.cmd == "doctor":
        return asyncio.run(run_doctor())
    if args.cmd == "login":
        return _cmd_login(args)
    aria_dir = _home_aria_dir()
    print(f"Config: {aria_dir / 'local.env'}")
    print(f"SQLite: {aria_dir / 'aria.db'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
