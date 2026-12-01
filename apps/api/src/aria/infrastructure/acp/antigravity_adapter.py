"""Official Antigravity CLI (`agy acp`) adapter in Policy-Safe Single-Active Account Mode."""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path

from acp.schema import McpServerStdio

from aria.domain.acp_profiles import (
    ACPProfile,
    classify_acp_error,
    pick_primary_active_profile,
    select_active_acp_profile,
)
from aria.domain.entities import AgentCapabilities, AgentRole, AgentTaskResult
from aria.domain.events import DomainEvent, EventKind
from aria.domain.ports import ACPProfileRepoPort, ApprovalCallback, MCPPort
from aria.domain.work_privacy import is_acp_allowed
from aria.infrastructure.acp.acp_pool import WarmACPSessionPool
from aria.infrastructure.acp.acp_runner import resolve_agy_binary, run_acp_stdio_attempt
from aria.infrastructure.config.settings import Settings

resolve_agy_binary = resolve_agy_binary


class AntigravityACPAdapter:
    """Implements AgentGatewayPort using `agy acp` with strictly 1 active Google account at a time."""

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
        privacy = self._settings.build_work_privacy_config()
        if not is_acp_allowed(privacy):
            return AgentCapabilities(
                agent_id="antigravity-acp",
                display_name="Antigravity CLI (agy acp)",
                protocol="ACP/1.0",
                roles=(),
                available=False,
                notes="Disabled by Work Privacy Strict Offline Mode (Ollama / Corporate only)",
            )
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

    async def _resolve_single_active(self) -> tuple[ACPProfile | None, str | None]:
        if self._profiles is None:
            return None, "No ACP profile repository configured."
        all_profiles = await self._profiles.list_profiles()
        now = datetime.now(UTC)
        active = select_active_acp_profile(all_profiles, now)
        if active is not None:
            return active, None
        selected = pick_primary_active_profile(all_profiles)
        if selected is None:
            return None, (
                "No active Antigravity account selected (all profiles paused). "
                "Select one in the top bar or Fleet UI, or use $0 Native Engine."
            )
        return None, (
            f"Active Antigravity profile '{selected.label}' is {selected.status.value} "
            f"({selected.last_error or 'cooldown/auth'}). "
            "Switch accounts manually in the top bar or Fleet UI."
        )

    async def run_task(
        self,
        session_id: str,
        prompt: str,
        role: AgentRole,
        on_event: Callable[[DomainEvent], Awaitable[None]],
        on_permission: ApprovalCallback,
        mission_id: str,
    ) -> AgentTaskResult:
        privacy = self._settings.build_work_privacy_config()
        if not is_acp_allowed(privacy):
            return AgentTaskResult(
                agent_id="antigravity-acp",
                role=role,
                content="",
                success=False,
                error="ACP disabled in strict offline Work Privacy Mode (Ollama / Corporate only).",
            )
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

        active, blocked_reason = await self._resolve_single_active()
        if active is None:
            return AgentTaskResult(
                agent_id="antigravity-acp",
                role=role,
                content="",
                success=False,
                error=blocked_reason or "No active Antigravity account available.",
            )

        await on_event(
            DomainEvent(
                mission_id=mission_id,
                kind=EventKind.THOUGHT_DELTA,
                agent_role=role.value,
                payload={
                    "text": (
                        f"[Antigravity Account] Using active profile '{active.label}' "
                        f"({active.tier.value})...\n"
                    )
                },
            )
        )
        res = await run_acp_stdio_attempt(
            exe=exe,
            app_data_dir=active.app_data_dir,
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
            await self._profiles.record_usage(active.id)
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
            active.id, decision.next_status, decision.cooldown_seconds, err_msg
        )
        await on_event(
            DomainEvent(
                mission_id=mission_id,
                kind=EventKind.THOUGHT_DELTA,
                agent_role=role.value,
                payload={
                    "text": (
                        f"[Antigravity Account] '{active.label}' hit {decision.category}. "
                        "Auto-switching Google accounts is disabled (policy-safe mode). "
                        "Switch account manually in the top bar or Fleet UI if quota is low.\n"
                    )
                },
            )
        )
        return res

    async def cancel(self, session_id: str) -> None:
        if ev := self._cancel_flags.get(session_id):
            ev.set()

    async def close_session(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)
        self._cancel_flags.pop(session_id, None)

    async def close_warm_sessions(self) -> None:
        await self._pool.close_all()

    async def shutdown(self) -> None:
        await self._pool.close_all()
