"""Zero-clone standalone CLI (`aria start --work`, `aria open`, `aria login`, `aria doctor`)."""

import argparse
import asyncio
import os
import subprocess
import sys
import threading
import time
import webbrowser

import uvicorn

from aria.cli_env import (
    build_pair_url as build_pair_url,
)
from aria.cli_env import (
    cmd_open,
    home_aria_dir,
    parse_env_file,
    probe_tcp,
)
from aria.cli_env import (
    ensure_local_env as ensure_local_env,
)
from aria.doctor import run_doctor
from aria.infrastructure.acp.antigravity_adapter import resolve_agy_binary
from aria.infrastructure.config.settings import get_settings
from aria.service_manager import (
    install_background_service,
    is_service_installed,
    service_file_path,
    uninstall_background_service,
)

_probe_tcp = probe_tcp


def _configure_start_env(args: argparse.Namespace) -> tuple[str, str, int, str]:
    aria_dir = home_aria_dir()
    env_file, token = ensure_local_env(aria_dir)
    for k, v in parse_env_file(env_file).items():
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
    redacted_url = f"{pair_url.split('token=')[0]}token=[REDACTED]" if "token=" in pair_url else pair_url
    print(f"  Open UI  : {redacted_url}")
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

    p_open = sub.add_parser("open", help="Open Web UI paired directly to your local runner")
    open_mode = p_open.add_mutually_exclusive_group()
    open_mode.add_argument("--work", action="store_true")
    open_mode.add_argument("--strict-offline", action="store_true")
    open_mode.add_argument("--personal", action="store_true")
    p_open.add_argument("--port", type=int, default=8765)
    p_open.add_argument("--web-url", default="https://aria.dirzaaulia.com")
    p_open.add_argument("--start", action="store_true", help="Start local runner if offline")

    sub.add_parser("doctor", help="Check local CLI, database, and toolchain health")
    p_login = sub.add_parser("login", help="Sign in to an Antigravity ACP profile")
    p_login.add_argument("--app-data-dir", default="antigravity-cli")
    sub.add_parser("config", help="Print local config & database paths")

    args = parser.parse_args(argv)
    if args.cmd == "start":
        return _cmd_start(args)
    if args.cmd == "open":
        return cmd_open(args)
    if args.cmd == "service":
        return _cmd_service(args)
    if args.cmd == "doctor":
        return asyncio.run(run_doctor())
    if args.cmd == "login":
        return _cmd_login(args)
    aria_dir = home_aria_dir()
    print(f"Config: {aria_dir / 'local.env'}")
    print(f"SQLite: {aria_dir / 'aria.db'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
