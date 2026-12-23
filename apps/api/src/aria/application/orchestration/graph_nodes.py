"""Pure orchestration helpers for building execution & review prompts."""

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from aria.application.orchestration.graph_state import MissionGraphState
from aria.application.orchestration.strategies import is_read_only_plan_command
from aria.domain.entities import AgentRole, AgentTaskResult, ApprovalRequest, ApprovalStatus
from aria.domain.events import DomainEvent, EventKind
from aria.domain.policies import SafetyDecision
from aria.domain.ports import AgentGatewayPort, ApprovalCallback


def route_after_approval(state: MissionGraphState) -> str:
    return "execute" if state.get("approved", True) else "__end__"


def route_after_review(state: MissionGraphState) -> str:
    return "execute" if state.get("review_needs_fix", False) else "__end__"


def route_after_verify(state: MissionGraphState) -> str:
    if state["mode"] in ("mission", "team") and not state.get("execution_applied", False):
        return "review"
    failed = not state.get("quality_passed", True)
    if failed and state.get("retry_count", 0) < state.get("max_retries", 2):
        return "execute"
    return "review"


def select_execution_role(objective: str) -> AgentRole:
    if is_read_only_plan_command(objective):
        return AgentRole.RESEARCHER
    low = objective.lower()
    if "android" in low or "compose" in low or "kotlin" in low:
        return AgentRole.ANDROID_SPECIALIST
    return AgentRole.IMPLEMENTER


def build_execution_prompt(state: MissionGraphState) -> str:
    steps_txt = "\n".join(f"- {s}" for s in state["plan_steps"])
    hist = state.get("conversation_history", "").strip()
    hist_block = f"\n\nPrior Conversation Turns:\n{hist}" if hist else ""
    brief = state.get("swarm_brief", "").strip()
    brief_block = f"\n\nSwarm Reconnaissance Brief:\n{brief}" if brief else ""
    feedback = state.get("verify_feedback", "").strip()
    retry_block = (
        f"\n\nPREVIOUS VERIFICATION FAILED (Attempt {state.get('retry_count', 0)}). "
        f"Fix these issues:\n{feedback}"
        if feedback
        else ""
    )
    ro_directive = (
        "\n\n[READ-ONLY PLANNING MODE]: Inspect relevant files using read-only tools only. "
        "Present a structured plan or clarifying questions and STOP for user approval. "
        "Do NOT edit files or execute implementation changes."
        if is_read_only_plan_command(state["objective"])
        else ""
    )
    return (
        f"Objective: {state['objective']}{ro_directive}\n\nPlan:\n{steps_txt}"
        f"{hist_block}{brief_block}{retry_block}\n\nContext:\n{state['context_text']}"
    )


def build_review_prompt(state: MissionGraphState) -> str:
    modified = ", ".join(state.get("files_modified", [])) or "none"
    return (
        f"Objective: {state['objective']}\n"
        f"Files Modified: {modified}\n"
        f"Quality Passed: {state.get('quality_passed', True)}\n"
        f"Quality Summary: {state.get('quality_summary', '')}\n\n"
        f"Agent Output:\n{state.get('agent_output', '')[:3000]}"
    )


def build_plan_approval(state: MissionGraphState, apr_id: str, safety: SafetyDecision) -> ApprovalRequest:
    return ApprovalRequest(
        id=apr_id,
        mission_id=state["mission_id"],
        action_type="mission_plan_execution",
        title="Approve execution plan before modifying isolated worktree",
        details={"steps": state["plan_steps"], "reason": safety.reason, "worktree": state["worktree_path"]},
        risk_level=safety.risk_level if safety.requires_approval else "medium",
        status=ApprovalStatus.PENDING,
    )


def manifest_to_payload(m: object) -> dict[str, object]:
    return {
        "rules_loaded": list(getattr(m, "rules_loaded", ())),
        "repo_map_chars": getattr(m, "repo_map_chars", 0),
        "memory_hits": getattr(m, "memory_hits", 0),
        "attached_files": list(getattr(m, "attached_files", ())),
        "total_chars": getattr(m, "total_chars", 0),
        "budget_chars": getattr(m, "budget_chars", 0),
    }


def build_verified_lesson(state: MissionGraphState, verdict_summary: str) -> str:
    modified = ", ".join(state.get("files_modified", [])) or "none"
    return (
        f"Objective: {state['objective']}\n"
        f"Files Modified: {modified}\n"
        f"Engine: {state.get('engine_used') or state.get('engine', 'auto')}\n"
        f"Verification: {verdict_summary}"
    )


async def cancel_active_session(
    active_sessions: dict[str, tuple[AgentGatewayPort, str]], mission_id: str
) -> None:
    if entry := active_sessions.get(mission_id):
        gw, sid = entry
        await gw.cancel(sid)


async def _run_gateway(
    gw: AgentGatewayPort,
    state: MissionGraphState,
    prompt: str,
    role: AgentRole,
    publish: Callable[[DomainEvent], Awaitable[None]],
    wait_permission: ApprovalCallback | None,
    active_sessions: dict[str, tuple[AgentGatewayPort, str]] | None = None,
) -> AgentTaskResult:
    caps = await gw.discover()
    if not caps.available:
        return AgentTaskResult(
            agent_id=caps.agent_id, role=role, content="", success=False, error="Unavailable"
        )
    sid = await gw.start_session(Path(state["worktree_path"]), role)
    if active_sessions is not None:
        active_sessions[state["mission_id"]] = (gw, sid)
    try:

        async def _perm(req: ApprovalRequest) -> bool:
            return await wait_permission(req) if wait_permission else False

        return await gw.run_task(sid, prompt, role, publish, _perm, state["mission_id"])
    finally:
        if active_sessions is not None:
            active_sessions.pop(state["mission_id"], None)
        await gw.close_session(sid)


async def execute_hybrid_gateways(
    *,
    acp: AgentGatewayPort,
    native: AgentGatewayPort | None,
    state: MissionGraphState,
    prompt: str,
    role: AgentRole,
    publish: Callable[[DomainEvent], Awaitable[None]],
    wait_permission: ApprovalCallback | None,
    active_sessions: dict[str, tuple[AgentGatewayPort, str]] | None = None,
    opencode: AgentGatewayPort | None = None,
) -> tuple[str, AgentTaskResult] | None:
    engine = state.get("engine", "auto")
    if engine == "native" and native is not None:
        res = await _run_gateway(native, state, prompt, role, publish, wait_permission, active_sessions)
        return ("native", res) if res.success else None
    if engine in ("auto", "acp"):
        if (await acp.discover()).available or engine == "acp":
            acp_res = await _run_gateway(acp, state, prompt, role, publish, wait_permission, active_sessions)
            if acp_res.success:
                return ("acp", acp_res)
            fail_reason = acp_res.error or "ACP failed"
        else:
            fail_reason = "agy CLI not installed"
        if engine == "auto" and opencode is not None and (await opencode.discover()).available:
            oc_res = await _run_gateway(
                opencode, state, prompt, role, publish, wait_permission, active_sessions
            )
            if oc_res.success:
                return ("opencode", oc_res)
            fail_reason = oc_res.error or fail_reason
        if engine == "auto" and native is not None:
            await publish(
                DomainEvent(
                    mission_id=state["mission_id"],
                    kind=EventKind.THOUGHT_DELTA,
                    agent_role=role.value,
                    payload={"text": f"[Hybrid Routing] {fail_reason}; running on Native $0 Engine...\n"},
                )
            )
            nat_res = await _run_gateway(
                native, state, prompt, role, publish, wait_permission, active_sessions
            )
            return ("native", nat_res) if nat_res.success else None
    return None


def compute_verify_outcome(state: MissionGraphState, verdict_passed: bool, summary: str) -> dict[str, Any]:
    retries, max_r = state.get("retry_count", 0), state.get("max_retries", 2)
    if not verdict_passed and retries < max_r:
        return {
            "quality_passed": False,
            "quality_summary": summary,
            "retry_count": retries + 1,
            "verify_feedback": summary,
        }
    return {"quality_passed": verdict_passed, "quality_summary": summary, "verify_feedback": ""}
