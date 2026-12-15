"""Automated live local system diagnosis endpoint (`GET /api/system/diagnose`)."""

import logging
import shutil
import socket
import sys
from typing import Any

import httpx
from fastapi import APIRouter, Request
from sqlalchemy import text

from aria.domain.acp_profiles import ACPProfileStatus
from aria.domain.work_privacy import is_local_database_url
from aria.infrastructure.acp.acp_runner import resolve_agy_binary
from aria.infrastructure.tools.android_tools import resolve_adb_cli
from aria.presentation.container import AppContainer
from aria.service_manager import is_service_installed

logger = logging.getLogger("aria.system_diag")

router = APIRouter(prefix="/api/system", tags=["System Diagnostics"])


async def _check_ollama(configured_url: str) -> dict[str, Any]:
    base = (configured_url.strip() or "http://127.0.0.1:11434/v1").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=1.5) as client:
            resp = await client.get(f"{base}/models")
            if resp.status_code == 200:
                items = resp.json().get("data") or []
                return {
                    "id": "ollama",
                    "label": "Local Ollama ($0 Offline)",
                    "status": "ok",
                    "detail": f"{base} ({len(items)} model(s) loaded)",
                    "fix_cmd": None if items else "ollama pull qwen2.5-coder:7b",
                }
    except Exception:
        logger.debug("ollama probe failed", exc_info=True)
    fix = (
        "brew install ollama && ollama pull qwen2.5-coder:7b"
        if sys.platform == "darwin"
        else "ollama pull qwen2.5-coder:7b"
    )
    return {
        "id": "ollama",
        "label": "Local Ollama ($0 Offline)",
        "status": "opt",
        "detail": "Not running on 127.0.0.1:11434 (optional offline fallback)",
        "fix_cmd": fix,
    }


@router.get("/diagnose")
async def diagnose_local_system(request: Request) -> dict[str, Any]:
    c: AppContainer = request.app.state.container
    s = c.settings
    is_sqlite = bool(getattr(c.db, "is_sqlite", False))
    db_ok = False
    try:
        async with c.db.session_factory() as session:
            await session.execute(text("SELECT 1"))
            db_ok = True
    except Exception:
        db_ok = False

    db_backend = "sqlite" if is_sqlite else "postgresql"
    git_bin = shutil.which("git")
    agy_exe = resolve_agy_binary(s.agy_binary)
    profs = await c.acp_profile_repo.list_profiles()
    active_prof = next((p for p in profs if p.enabled), None)
    agy_status = "ok" if agy_exe else "warn"
    agy_detail = str(agy_exe) if agy_exe else "Optional: install Antigravity CLI for ACP mode"
    agy_fix: str | None = None
    if agy_exe and active_prof and active_prof.status == ACPProfileStatus.AUTH_REQUIRED:
        agy_status = "warn"
        agy_detail = f"Profile '{active_prof.label}' needs Google sign-in"
        agy_fix = f"aria login --app-data-dir {active_prof.app_data_dir}"
    elif not agy_exe and sys.platform == "darwin":
        agy_fix = "curl -fsSL https://antigravity.google/cli/install.sh | bash"

    and_info = await c.verifier.android_status()
    studio_info = (
        await c.verifier.android_studio_status()
        if hasattr(c.verifier, "android_studio_status")
        else {"available": False, "details": ""}
    )
    adb_exe = resolve_adb_cli()
    ollama_chk = await _check_ollama(s.ollama_base_url)

    providers = c.llm_router.provider_status()
    usable = [p["id"] for p in providers if p.get("configured") and not p.get("privacy_blocked")]

    checks: list[dict[str, Any]] = [
        {
            "id": "database",
            "label": "Local Database & Checkpointer",
            "status": "ok" if (db_ok and c.db.checkpointer is not None) else "fail",
            "detail": f"{db_backend} · localhost={is_local_database_url(s.database_url)}",
            "fix_cmd": None,
        },
        {
            "id": "git",
            "label": "Git Worktree CLI",
            "status": "ok" if git_bin else "fail",
            "detail": git_bin or "git executable not found on PATH",
            "fix_cmd": None if git_bin else ("brew install git" if sys.platform == "darwin" else None),
        },
        {
            "id": "agy",
            "label": "Antigravity CLI (agy)",
            "status": agy_status,
            "detail": agy_detail,
            "fix_cmd": agy_fix,
        },
        ollama_chk,
        {
            "id": "llm_fallback",
            "label": "$0 Allowed LLM Fallback",
            "status": "ok" if (usable or ollama_chk["status"] == "ok") else "warn",
            "detail": ", ".join(usable) if usable else "No fallback keys or Ollama configured",
            "fix_cmd": None if usable else "aria config",
        },
        {
            "id": "android_cli",
            "label": "Android CLI & ADB",
            "status": "ok" if and_info.get("available") else "opt",
            "detail": f"android={and_info.get('binary') or 'absent'} · adb={adb_exe or 'absent'}",
            "fix_cmd": None,
        },
        {
            "id": "android_studio",
            "label": "Android Studio Bridge",
            "status": "ok" if studio_info.get("available") else "opt",
            "detail": str(
                studio_info.get("details") or "Open Android Studio to inspect live Compose previews"
            ),
            "fix_cmd": None,
        },
    ]

    core_score = (
        (35 if db_ok else 0)
        + (25 if git_bin else 0)
        + (40 if (agy_status == "ok" or usable or ollama_chk["status"] == "ok") else 0)
    )
    summary = (
        "Ready to code on this machine."
        if core_score == 100
        else "Local runner online — complete highlighted item(s) below."
    )
    return {
        "os": sys.platform,
        "hostname": socket.gethostname(),
        "python": sys.version.split()[0],
        "work_privacy_mode": s.work_privacy_mode,
        "service_installed": is_service_installed(),
        "database": {"backend": db_backend, "ok": db_ok, "local_only": is_local_database_url(s.database_url)},
        "checks": checks,
        "ready_score": core_score,
        "summary": summary,
    }
