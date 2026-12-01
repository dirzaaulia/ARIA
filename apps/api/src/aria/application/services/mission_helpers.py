"""Pure application helpers for MissionService (restart-safe reply & worktree mapping)."""

from pathlib import Path
from typing import Any

from aria.application.orchestration.graph_state import MissionGraphState
from aria.domain.entities import Mission, MissionStatus, WorktreeSession
from aria.domain.events import DomainEvent, EventKind
from aria.domain.ports import ConversationRepoPort, EventBusPort, MissionRepoPort


def initial_mission_state(
    mission: Mission, conversation_history: str = "", engine: str = "auto"
) -> MissionGraphState:
    return {
        "mission_id": mission.id,
        "workspace_id": mission.workspace_id,
        "worktree_path": mission.worktree_path or ".",
        "objective": mission.objective,
        "mode": mission.mode.value,
        "engine": engine,
        "engine_used": "",
        "conversation_history": conversation_history,
        "plan_steps": [],
        "context_text": "",
        "agent_output": "",
        "files_modified": [],
        "quality_passed": True,
        "quality_summary": "",
        "approved": True,
        "retry_count": 0,
        "max_retries": 2,
        "verify_feedback": "",
        "review_notes": "",
        "execution_applied": False,
    }


async def persist_fallback_reply(
    convs: ConversationRepoPort, mission: Mission, out: dict[str, Any]
) -> None:
    if not mission.conversation_id:
        return
    reply = mission.final_output or "Task completed."
    meta = {
        "status": mission.status.value,
        "mode": mission.mode.value,
        "quality_passed": out.get("quality_passed", True),
        "quality_summary": out.get("quality_summary", ""),
        "files_modified": out.get("files_modified", []),
    }
    await convs.append_message(
        mission.conversation_id,
        role="assistant",
        content=reply,
        mission_id=mission.id,
        metadata=meta,
    )


def mission_worktree_session(mission: Mission, repo_root: Path) -> WorktreeSession:
    return WorktreeSession(
        mission_id=mission.id,
        workspace_id=mission.workspace_id,
        repo_root=repo_root,
        worktree_path=Path(mission.worktree_path or repo_root),
        branch_name=mission.worktree_branch or "HEAD",
        base_commit="HEAD",
    )


async def reconcile_stale_running_missions(
    repo: MissionRepoPort, convs: ConversationRepoPort | None
) -> int:
    """Mark missions left in RUNNING after an unclean shutdown as FAILED."""
    count = 0
    for m in await repo.list_missions(limit=100):
        if m.status != MissionStatus.RUNNING:
            continue
        m.status = MissionStatus.FAILED
        m.error = "Interrupted by server restart"
        await repo.update_mission(m)
        if m.conversation_id and convs is not None:
            await convs.append_message(
                m.conversation_id,
                role="assistant",
                content="Execution interrupted by server restart.",
                mission_id=m.id,
                metadata={"status": m.status.value, "mode": m.mode.value},
            )
        count += 1
    return count


async def emit_approval_required(bus: EventBusPort, req: Any) -> None:
    await bus.publish(
        DomainEvent(
            mission_id=req.mission_id,
            kind=EventKind.APPROVAL_REQUIRED,
            payload={"approval_id": req.id, "title": req.title, "details": req.details},
        )
    )


async def emit_mission_completed(bus: EventBusPort, mission: Mission, out: dict[str, Any]) -> None:
    await bus.publish(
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
