"""Cross-platform internal toolchain, privacy & database diagnostic (`uv run python -m aria.doctor`)."""

import asyncio
import os
import shutil
import sqlite3
import sys
from pathlib import Path
from typing import cast

import httpx
import psycopg
from acp import Client, spawn_agent_process

from aria.domain.work_privacy import is_local_database_url
from aria.infrastructure.acp.antigravity_adapter import resolve_agy_binary
from aria.infrastructure.config.settings import get_settings
from aria.infrastructure.tools.android_tools import resolve_adb_cli, resolve_android_cli


class _NoopClient:
    async def session_update(self, *args: object, **kwargs: object) -> None:
        return None

    async def request_permission(self, *args: object, **kwargs: object) -> object:
        raise RuntimeError("Unexpected permission check during doctor probe")


async def run_doctor() -> int:
    s = get_settings()
    privacy = s.build_work_privacy_config()
    print(f"A.R.I.A. Doctor · OS={sys.platform} · Python={sys.version.split()[0]}")
    print(
        f"  [INFO] Work Privacy Mode: {'ENABLED' if privacy.enabled else 'DISABLED'}"
        + (f" · allowed={sorted(privacy.allowed_providers)}" if privacy.enabled else "")
    )
    failures = 0

    tools = ("git", "uv", "node", "npm") if privacy.enabled else ("git", "uv", "node", "npm", "tailscale")
    for tool in tools:
        p = shutil.which(tool)
        print(f"  [{'OK' if p else 'MISSING'}] {tool}: {p or 'not on PATH'}")
        if tool in ("git", "uv", "node") and not p:
            failures += 1

    android_exe = resolve_android_cli()
    adb_exe = resolve_adb_cli()
    print(f"  [{'OK' if android_exe else 'OPT'}] android CLI: {android_exe or 'optional (for Android/KMP)'}")
    print(f"  [{'OK' if adb_exe else 'OPT'}] adb: {adb_exe or 'optional (for Android Studio/device)'}")

    agy = resolve_agy_binary(s.agy_binary)
    print(f"  [{'OK' if agy else 'MISSING'}] agy CLI: {agy or 'not installed'}")
    if agy:
        try:
            async with spawn_agent_process(
                lambda _c: cast(Client, _NoopClient()),
                str(agy),
                "acp",
                "--stdio",
                f"--app-data-dir={s.agy_app_data_dir}",
                env=dict(os.environ),
                cwd=str(Path.cwd()),
            ) as (conn, _p):
                await asyncio.wait_for(conn.initialize(protocol_version=1), timeout=15)
                sess = await asyncio.wait_for(
                    conn.new_session(cwd=str(Path.cwd()), mcp_servers=[]), timeout=15
                )
                print(f"  [OK] agy acp session auth ready (session={sess.session_id[:12]}...)")
        except Exception as exc:
            print(f"  [WARN] agy acp auth needs `agy acp --login`: {exc}")

    if privacy.enabled and not is_local_database_url(s.database_url):
        print(f"  [FAIL] Work Privacy Mode requires local PostgreSQL URL (got {s.database_url})")
        failures += 1

    if s.is_sqlite:
        try:
            raw = s.database_url.strip()
            path_part = raw.split(":///", 1)[-1] if ":///" in raw else raw.split("://", 1)[-1]
            db_target = ":memory:" if ":memory:" in raw else str(Path(path_part).expanduser())
            conn_sq = sqlite3.connect(db_target)
            conn_sq.execute("SELECT 1").fetchone()
            conn_sq.close()
            print(f"  [OK] Embedded SQLite ready ({db_target})")
        except Exception as exc:
            print(f"  [FAIL] SQLite check failed ({s.database_url}): {exc}")
            failures += 1
    else:
        try:
            conn = psycopg.connect(s.database_url, connect_timeout=5)
            exts = [r[0] for r in conn.execute("SELECT extname FROM pg_extension").fetchall()]
            conn.close()
            print(f"  [OK] PostgreSQL pgvector connected (extensions={exts})")
        except Exception as exc:
            print(f"  [FAIL] PostgreSQL unreachable ({s.database_url}): {exc}")
            failures += 1

    if s.ollama_base_url.strip():
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                r = await client.get(f"{s.ollama_base_url.strip().rstrip('/')}/models")
                ok = r.status_code == 200
                st_lbl = "OK" if ok else "WARN"
                print(f"  [{st_lbl}] Local Ollama ({s.ollama_base_url}): HTTP {r.status_code}")
        except Exception as exc:
            print(f"  [WARN] Local Ollama unreachable ({s.ollama_base_url}): {exc}")

    keys = {
        "GROQ_API_KEY": bool(s.groq_api_key),
        "SAMBANOVA_API_KEY": bool(s.sambanova_api_key),
        "CLOUDFLARE_API_TOKEN": bool(s.cloudflare_api_token and s.cloudflare_account_id),
        "GEMINI_API_KEY": bool(s.gemini_api_key),
        "OPENROUTER_API_KEY": bool(s.openrouter_api_key),
    }
    print(f"  [INFO] $0 REST Keys: {keys}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_doctor()))
