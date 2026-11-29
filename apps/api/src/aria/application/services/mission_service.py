"""Application Use Cases coordinating missions, worktrees, approvals, and live events."""

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from aria.application.orchestration.langgraph_engine import LangGraphOrchestrator
from aria.application.orchestration.strategies import OrchestrationStrategy
from aria.application.services.mission_helpers import (
    initial_mission_state,
    mission_worktree_session,
    persist_fallback_reply,
    reconcile_stale_running_missions,
)
from aria.domain.entities import (
    ApprovalRequest,
    ApprovalStatus,
    ExecutionMode,
    Mission,
    MissionStatus,
    WorktreeSession,
)
from aria.domain.events import DomainEvent, EventKind
from aria.domain.ports import (
    ApprovalPort,
    ConversationRepoPort,
    EventBusPort,
    MissionRepoPort,
    WorkspacePort,
)

logger = logging.getLogger("aria.mission_service")


class MissionService:
    """Primary application facade used by Presentation API routers."""

    def __init__(
        self,
        repo: MissionRepoPort,
        approvals: ApprovalPort,
        workspaces: WorkspacePort,
        strategy: OrchestrationStrategy,
        orchestrator: LangGraphOrchestrator,
        event_bus: EventBusPort,
        convs: ConversationRepoPort | None = None,
    ) -> None:
        self._repo = repo
        self._approvals = approvals
        self._workspaces = workspaces
        self._strategy = strategy
        self._orchestrator = orchestrator
        self._bus = event_bus
        self._convs = convs
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._permission_futures: dict[str, asyncio.Future[bool]] = {}
        self._completion_hooks: dict[str, Callable[[Mission, dict[str, Any]], Awaitable[None]]] = {}

    async def wait_for_tool_permission(self, req: ApprovalRequest) -> bool:
        await self._approvals.create_approval(req)
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[bool] = loop.create_future()
        self._permission_futures[req.id] = fut
        await self._bus.publish(
            DomainEvent(
                mission_id=req.mission_id,
                kind=EventKind.APPROVAL_REQUIRED,
                payload={"approval_id": req.id, "title": req.title, "details": req.details},
            )
        )
        try:
            return await asyncio.wait_for(fut, timeout=300.0)
        except TimeoutError:
            await self._approvals.resolve_approval(req.id, ApprovalStatus.REJECTED, "Timed out")
            return False
        finally:
            self._permission_futures.pop(req.id, None)

    async def dispatch_mission(
        self,
        workspace_id: str,
        workspace_path: Path,
        objective: str,
        requested_mode: ExecutionMode,
        conversation_id: str | None = None,
        worktree_session: WorktreeSession | None = None,
        conversation_history: str = "",
        on_complete: Callable[[Mission, dict[str, Any]], Awaitable[None]] | None = None,
        engine: str = "auto",
    ) -> Mission:
        mission_id = f"msn-{uuid.uuid4().hex[:10]}"
        mode = self._strategy.resolve_mode(objective, requested_mode)
        wt = worktree_session or self._workspaces.create_worktree(mission_id, workspace_id, workspace_path)

        mission = Mission(
            id=mission_id,
            workspace_id=workspace_id,
            conversation_id=conversation_id,
            objective=objective,
            mode=mode,
            status=MissionStatus.RUNNING,
            active_roles=self._strategy.select_roles(objective, mode),
            worktree_path=str(wt.worktree_path),
            worktree_branch=wt.branch_name,
        )
        await self._repo.create_mission(mission)
        if on_complete is not None:
            self._completion_hooks[mission_id] = on_complete
        await self._bus.publish(
            DomainEvent(
                mission_id=mission_id,
                kind=EventKind.WORKTREE_READY,
                payload={"worktree_path": str(wt.worktree_path), "branch": wt.branch_name},
            )
        )
        task = asyncio.create_task(self._execute_mission(mission, conversation_history, engine))
        self._tasks[mission_id] = task
        task.add_done_callback(lambda _t: self._tasks.pop(mission_id, None))
        return mission

    async def _execute_mission(
        self, mission: Mission, conversation_history: str = "", engine: str = "auto"
    ) -> None:
        state = initial_mission_state(mission, conversation_history, engine=engine)
        try:
            out, interrupted = await self._orchestrator.run(state)
            await self._finalize_state(mission, out, interrupted)
        except asyncio.CancelledError:
            mission.status = MissionStatus.CANCELLED
            await self._repo.update_mission(mission)
            self._completion_hooks.pop(mission.id, None)
        except Exception as exc:
            logger.exception("Mission %s failed", mission.id)
            mission.status = MissionStatus.FAILED
            mission.error = str(exc)
            await self._repo.update_mission(mission)
            hook = self._completion_hooks.pop(mission.id, None)
            if hook is not None:
                await hook(mission, {"error": str(exc), "quality_passed": False})
            await self._bus.publish(
                DomainEvent(mission_id=mission.id, kind=EventKind.MISSION_FAILED, payload={"error": str(exc)})
            )

    async def _finalize_state(self, mission: Mission, out: dict[str, Any], interrupted: bool) -> None:
        if interrupted:
            mission.status = MissionStatus.WAITING_APPROVAL
            mission.plan_steps = list(out.get("plan_steps", []))
            await self._repo.update_mission(mission)
            return

        mission.plan_steps = list(out.get("plan_steps", []))
        mission.final_output = str(out.get("agent_output", ""))
        if not out.get("approved", True):
            mission.status = MissionStatus.CANCELLED
        elif mission.mode in (ExecutionMode.MISSION, ExecutionMode.TEAM) and not out.get(
            "quality_passed", True
        ):
            mission.status = MissionStatus.FAILED
            mission.error = str(out.get("quality_summary") or "Coding mission failed verification")
        else:
            mission.status = MissionStatus.COMPLETED
        await self._repo.update_mission(mission)
        hook = self._completion_hooks.pop(mission.id, None)
        if hook is not None:
            await hook(mission, out)
        elif mission.conversation_id and self._convs is not None:
            await persist_fallback_reply(self._convs, mission, out)
        await self._bus.publish(
            DomainEvent(
                mission_id=mission.id,
                kind=EventKind.MISSION_COMPLETED,
                payload={
                    "output": mission.final_output,
                    "quality_passed": out.get("quality_passed", True),
                    "quality_summary": out.get("quality_summary", ""),
                },
            )
        )

    async def resolve_approval(
        self, approval_id: str, approved: bool, note: str = ""
    ) -> ApprovalRequest | None:
        status = ApprovalStatus.APPROVED if approved else ApprovalStatus.REJECTED
        req = await self._approvals.resolve_approval(approval_id, status, note)
        if req is None:
            return None
        await self._bus.publish(
            DomainEvent(
                mission_id=req.mission_id,
                kind=EventKind.APPROVAL_RESOLVED,
                payload={"approval_id": approval_id, "approved": approved, "note": note},
            )
        )
        if fut := self._permission_futures.get(approval_id):
            if not fut.done():
                fut.set_result(approved)
            return req

        # Otherwise resume suspended LangGraph checkpoint
        mission = await self._repo.get_mission(req.mission_id)
        if mission and mission.status == MissionStatus.WAITING_APPROVAL:
            mission.status = MissionStatus.RUNNING
            await self._repo.update_mission(mission)

            async def _resume() -> None:
                out, interrupted = await self._orchestrator.resume(mission.id, approved)
                await self._finalize_state(mission, out, interrupted)

            task = asyncio.create_task(_resume())
            self._tasks[mission.id] = task
            task.add_done_callback(lambda _t: self._tasks.pop(mission.id, None))
        return req

    def build_worktree_session(self, mission: Mission, repo_root: Path) -> WorktreeSession:
        return mission_worktree_session(mission, repo_root)

    async def cancel_mission(self, mission_id: str) -> Mission | None:
        mission = await self._repo.get_mission(mission_id)
        if mission is None:
            return None
        if task := self._tasks.get(mission_id):
            task.cancel()
        for aid, fut in list(self._permission_futures.items()):
            if mission_id in aid and not fut.done():
                fut.set_result(False)
        mission.status, mission.error = MissionStatus.CANCELLED, "Cancelled by user"
        await self._repo.update_mission(mission)
        self._completion_hooks.pop(mission_id, None)
        await self._bus.publish(
            DomainEvent(
                mission_id=mission_id,
                kind=EventKind.MISSION_FAILED,
                payload={"cancelled": True, "error": "Cancelled by user"},
            )
        )
        return mission

    async def reconcile_orphaned_missions(self) -> int:
        return await reconcile_stale_running_missions(self._repo, self._convs)

    async def shutdown(self) -> None:
        for task in list(self._tasks.values()):
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks.values(), return_exceptions=True)
