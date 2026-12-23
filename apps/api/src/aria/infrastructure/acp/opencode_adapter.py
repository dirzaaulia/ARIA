"""OpenCode CLI (`opencode acp`) adapter implementing AgentGatewayPort over stdio ACP."""

import asyncio
import json
import logging
import os
import shutil
import time
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path

from acp import spawn_agent_process

from aria.domain.entities import AgentCapabilities, AgentRole, AgentTaskResult
from aria.domain.events import DomainEvent
from aria.domain.ports import ApprovalCallback
from aria.domain.work_privacy import is_acp_allowed
from aria.infrastructure.acp.acp_client_handler import BridgeACPClient
from aria.infrastructure.acp.acp_runner import drive_prompt
from aria.infrastructure.config.settings import Settings

logger = logging.getLogger("aria.opencode_acp")


def resolve_opencode_binary() -> Path | None:
    found = shutil.which("opencode")
    return Path(found) if found else None


class OpenCodeACPAdapter:
    """Runs `opencode acp` in the mission worktree backed by ARIA's $0 gateways."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._sessions: dict[str, Path] = {}
        self._cancel_flags: dict[str, asyncio.Event] = {}

    async def discover(self) -> AgentCapabilities:
        privacy = self._settings.build_work_privacy_config()
        if not is_acp_allowed(privacy):
            return AgentCapabilities(
                agent_id="opencode-acp",
                display_name="OpenCode CLI (opencode acp)",
                protocol="ACP/1.0",
                roles=(),
                available=False,
                notes="Disabled by Work Privacy Strict Offline Mode",
            )
        exe = resolve_opencode_binary()
        return AgentCapabilities(
            agent_id="opencode-acp",
            display_name="OpenCode CLI (opencode acp)",
            protocol="ACP/1.0",
            roles=(AgentRole.RESEARCHER, AgentRole.IMPLEMENTER, AgentRole.DEBUGGER, AgentRole.TEST_ENGINEER),
            available=exe is not None,
            notes=f"Binary: {exe}" if exe else "Install opencode-ai CLI to enable",
        )

    async def check_available(self) -> bool:
        allowed = is_acp_allowed(self._settings.build_work_privacy_config())
        return allowed and resolve_opencode_binary() is not None

    async def start_session(self, cwd: Path, role: AgentRole) -> str:
        sid = f"oc-{uuid.uuid4().hex[:10]}"
        self._sessions[sid] = cwd
        self._cancel_flags[sid] = asyncio.Event()
        return sid

    def _build_env(self) -> dict[str, str]:
        env = dict(os.environ)
        base_url = self._settings.corporate_base_url.strip().rstrip("/")
        api_key = self._settings.corporate_api_key.strip() or self._settings.openrouter_api_key.strip()
        if base_url and api_key:
            cfg = {
                "$schema": "https://opencode.ai/config.json",
                "provider": {
                    "jarvis": {
                        "npm": "@ai-sdk/openai-compatible",
                        "name": "Jarvis $0 Gateway",
                        "options": {"baseURL": base_url, "apiKey": api_key},
                        "models": {
                            "nvidia/nemotron-3.5-super-vl:free": {"name": "Nemotron 3.5 Super VL ($0)"},
                            "openai/gpt-oss-120b": {"name": "GPT-OSS 120B ($0)"},
                        },
                    }
                },
                "model": "jarvis/nvidia/nemotron-3.5-super-vl:free",
            }
            env["OPENCODE_CONFIG_CONTENT"] = json.dumps(cfg)
        return env

    async def run_task(
        self,
        session_id: str,
        prompt: str,
        role: AgentRole,
        on_event: Callable[[DomainEvent], Awaitable[None]],
        on_permission: ApprovalCallback,
        mission_id: str,
    ) -> AgentTaskResult:
        exe = resolve_opencode_binary()
        if exe is None:
            return AgentTaskResult("opencode-acp", role, "", success=False, error="opencode CLI not found")
        cwd = self._sessions.get(session_id, Path.cwd())
        cancel_ev = self._cancel_flags.setdefault(session_id, asyncio.Event())
        handler = BridgeACPClient(mission_id, role, cwd, on_event, on_permission)
        t0 = time.perf_counter()
        try:
            async with spawn_agent_process(
                lambda _conn: handler,  # type: ignore[arg-type]
                str(exe),
                "acp",
                cwd=str(cwd),
                env=self._build_env(),
            ) as (conn, _proc):
                await conn.initialize(protocol_version=1)
                sess = await conn.new_session(cwd=str(cwd), mcp_servers=[])
                res = await drive_prompt(
                    conn=conn,
                    acp_session_id=sess.session_id,
                    prompt=prompt,
                    handler=handler,
                    cancel_ev=cancel_ev,
                    timeout_s=float(self._settings.acp_task_timeout_s),
                    role=role,
                    on_abort=lambda: conn.cancel(session_id=sess.session_id),
                )
                elapsed_ms = int((time.perf_counter() - t0) * 1000)
                return AgentTaskResult(
                    agent_id="opencode-acp",
                    role=res.role,
                    content=res.content,
                    files_modified=res.files_modified,
                    success=res.success,
                    error=res.error,
                    model_used="opencode-acp ($0)",
                    duration_ms=elapsed_ms,
                )
        except Exception as exc:
            logger.exception("OpenCode ACP failed")
            return AgentTaskResult(
                agent_id="opencode-acp",
                role=role,
                content="",
                files_modified=tuple(handler.files_modified),
                success=False,
                error=str(exc),
                duration_ms=int((time.perf_counter() - t0) * 1000),
            )

    async def cancel(self, session_id: str) -> None:
        if ev := self._cancel_flags.get(session_id):
            ev.set()

    async def close_session(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)
        self._cancel_flags.pop(session_id, None)
