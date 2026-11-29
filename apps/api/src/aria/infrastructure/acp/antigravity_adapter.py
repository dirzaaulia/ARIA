"""Official Antigravity CLI (`agy acp`) adapter with Pro/Plus Tier-Weighted Round-Robin."""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path

from acp.schema import McpServerStdio

from aria.domain.acp_profiles import ACPProfile, classify_acp_error, select_next_acp_profile
from aria.domain.entities import AgentCapabilities, AgentRole, AgentTaskResult
from aria.domain.events import DomainEvent, EventKind
from aria.domain.ports import ACPProfileRepoPort, ApprovalCallback, MCPPort
from aria.infrastructure.acp.acp_pool import WarmACPSessionPool
from aria.infrastructure.acp.acp_runner import resolve_agy_binary, run_acp_stdio_attempt
from aria.infrastructure.config.settings import Settings

resolve_agy_binary = resolve_agy_binary


class AntigravityACPAdapter:
    """Implements AgentGatewayPort using `agy acp` across Pro -> Plus round-robin profiles."""

    def __init__(
        self,
        settings: Settings,
        mcp_registry: MCPPort | None = None,
        profile_repo: ACPProfileRepoPort | None = None,
    ) -> None:
        self._settings = settings
        self._mcp = mcp_registry
        self._profiles = profile_repo
        self._pool = WarmACPSessionPool(
            idle_ttl_s=settings.acp_pool_idle_ttl_s, max_warm=settings.acp_pool_max_warm
        )
        self._sessions: dict[str, Path] = {}
        self._cancel_flags: dict[str, asyncio.Event] = {}

    async def discover(self) -> AgentCapabilities:
        exe = resolve_agy_binary(self._settings.agy_binary)
        warm = self._pool.warm_count()
        base_note = f"Binary: {exe}" if exe else "Install agy CLI to enable"
        note = f"{base_note} · warm sessions: {warm}" if warm > 0 else base_note
        return AgentCapabilities(
            agent_id="antigravity-acp",
            display_name="Antigravity CLI (agy acp)",
            protocol="ACP/1.0",
            roles=(
                AgentRole.IMPLEMENTER,
                AgentRole.DEBUGGER,
                AgentRole.RESEARCHER,
                AgentRole.ANDROID_SPECIALIST,
                AgentRole.TEST_ENGINEER,
            ),
            available=exe is not None,
            notes=note,
        )

    async def start_session(self, cwd: Path, role: AgentRole) -> str:
        sid = f"acp-{role.value}-{uuid.uuid4().hex[:8]}"
        self._sessions[sid] = cwd
        self._cancel_flags[sid] = asyncio.Event()
        return sid

    async def _build_mcp_servers(self) -> list[McpServerStdio]:
        if self._mcp is None:
            return []
        servers = await self._mcp.list_servers()
        return [
            McpServerStdio(
                name=str(s["name"]),
                command=str(s["command"]),
                args=[str(a) for a in s.get("args", [])],
                env=[],
            )
            for s in servers
            if s.get("enabled", True)
        ]

    async def _next_profile(self, tried_ids: set[str]) -> ACPProfile | None:
        if self._profiles is None:
            return None
        all_profiles = await self._profiles.list_profiles()
        return select_next_acp_profile(all_profiles, datetime.now(UTC), exclude_ids=tried_ids)

    async def run_task(
        self,
        session_id: str,
        prompt: str,
        role: AgentRole,
        on_event: Callable[[DomainEvent], Awaitable[None]],
        on_permission: ApprovalCallback,
        mission_id: str,
    ) -> AgentTaskResult:
        exe = resolve_agy_binary(self._settings.agy_binary)
        cwd = self._sessions.get(session_id, Path.cwd())
        if exe is None:
            return AgentTaskResult(
                agent_id="antigravity-acp",
                role=role,
                content="",
                success=False,
                error="Official `agy` CLI not found on PATH.",
            )

        cancel_ev = self._cancel_flags.setdefault(session_id, asyncio.Event())
        mcp_servers = await self._build_mcp_servers()

        if self._profiles is None:
            return await run_acp_stdio_attempt(
                exe=exe,
                app_data_dir=self._settings.agy_app_data_dir,
                cwd=cwd,
                mcp_servers=mcp_servers,
                prompt=prompt,
                role=role,
                on_event=on_event,
                on_permission=on_permission,
                mission_id=mission_id,
                cancel_ev=cancel_ev,
                timeout_s=self._settings.acp_task_timeout_s,
                pool=self._pool,
            )

        tried_ids: set[str] = set()
        errors: list[str] = []
        while not cancel_ev.is_set():
            profile = await self._next_profile(tried_ids)
            if profile is None:
                break
            tried_ids.add(profile.id)
            await on_event(
                DomainEvent(
                    mission_id=mission_id,
                    kind=EventKind.THOUGHT_DELTA,
                    agent_role=role.value,
                    payload={
                        "text": f"[ACP Pool] Using profile '{profile.label}' ({profile.tier.value})...\n"
                    },
                )
            )
            res = await run_acp_stdio_attempt(
                exe=exe,
                app_data_dir=profile.app_data_dir,
                cwd=cwd,
                mcp_servers=mcp_servers,
                prompt=prompt,
                role=role,
                on_event=on_event,
                on_permission=on_permission,
                mission_id=mission_id,
                cancel_ev=cancel_ev,
                timeout_s=self._settings.acp_task_timeout_s,
                pool=self._pool,
            )
            if res.success:
                await self._profiles.record_usage(profile.id)
                return res
            err_msg = res.error or "Unknown ACP failure"
            if err_msg == "Cancelled by user":
                return res
            decision = classify_acp_error(
                err_msg,
                rate_limit_s=self._settings.acp_rate_limit_cooldown_s,
                quota_s=self._settings.acp_quota_cooldown_s,
            )
            await self._profiles.record_failure(
                profile.id, decision.next_status, decision.cooldown_seconds, err_msg
            )
            errors.append(f"{profile.id}({decision.category}): {err_msg}")
            if res.files_modified:
                return res

        return AgentTaskResult(
            agent_id="antigravity-acp",
            role=role,
            content="",
            success=False,
            error="All Antigravity ACP profiles exhausted or unavailable: "
            + ("; ".join(errors) or "none active"),
        )

    async def cancel(self, session_id: str) -> None:
        if ev := self._cancel_flags.get(session_id):
            ev.set()

    async def close_session(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)
        self._cancel_flags.pop(session_id, None)

    async def shutdown(self) -> None:
        await self._pool.close_all()
