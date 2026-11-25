"""Cross-platform internal toolchain & database diagnostic (`uv run python -m aria.doctor`)."""

import asyncio
import os
import shutil
import sys
from pathlib import Path
from typing import cast

import psycopg
from acp import Client, spawn_agent_process

from aria.infrastructure.acp.antigravity_adapter import resolve_agy_binary
from aria.infrastructure.config.settings import get_settings


class _NoopClient:
    async def session_update(self, *args: object, **kwargs: object) -> None:
        return None

    async def request_permission(self, *args: object, **kwargs: object) -> object:
        raise RuntimeError("Unexpected permission check during doctor probe")


async def run_doctor() -> int:
    s = get_settings()
    print(f"A.R.I.A. Doctor · OS={sys.platform} · Python={sys.version.split()[0]}")
    failures = 0

    for tool in ("git", "uv", "node", "npm", "tailscale"):
        p = shutil.which(tool)
        print(f"  [{'OK' if p else 'MISSING'}] {tool}: {p or 'not on PATH'}")
        if tool in ("git", "uv", "node") and not p:
            failures += 1

    android_exe = shutil.which("android") or next(
        (
            str(c)
            for c in (Path.home() / ".local/bin/android", Path("/opt/homebrew/bin/android"))
            if c.exists()
        ),
        None,
    )
    print(f"  [{'OK' if android_exe else 'OPT'}] android CLI: {android_exe or 'optional (for Android/KMP)'}")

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

    try:
        conn = psycopg.connect(s.database_url, connect_timeout=5)
        exts = [r[0] for r in conn.execute("SELECT extname FROM pg_extension").fetchall()]
        conn.close()
        print(f"  [OK] PostgreSQL pgvector connected (extensions={exts})")
    except Exception as exc:
        print(f"  [FAIL] PostgreSQL unreachable ({s.database_url}): {exc}")
        failures += 1

    keys = {
        "GEMINI_API_KEY": bool(s.gemini_api_key),
        "GROQ_API_KEY": bool(s.groq_api_key),
        "OPENROUTER_API_KEY": bool(s.openrouter_api_key),
    }
    print(f"  [INFO] $0 REST Keys: {keys}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_doctor()))
