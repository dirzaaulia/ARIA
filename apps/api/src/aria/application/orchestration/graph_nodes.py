"""Pure orchestration helpers for building execution & review prompts."""

from aria.application.orchestration.graph_state import MissionGraphState
from aria.domain.entities import AgentRole, ApprovalRequest, ApprovalStatus
from aria.domain.policies import SafetyDecision


def route_after_approval(state: MissionGraphState) -> str:
    return "execute" if state.get("approved", True) else "__end__"


def route_after_verify(state: MissionGraphState) -> str:
    if state["mode"] in ("mission", "team") and not state.get("execution_applied", False):
        return "review"
    failed = not state.get("quality_passed", True)
    if failed and state.get("retry_count", 0) < state.get("max_retries", 2):
        return "execute"
    return "review"


def select_execution_role(objective: str) -> AgentRole:
    low = objective.lower()
    if "android" in low or "compose" in low or "kotlin" in low:
        return AgentRole.ANDROID_SPECIALIST
    return AgentRole.IMPLEMENTER


def build_execution_prompt(state: MissionGraphState) -> str:
    steps_txt = "\n".join(f"- {s}" for s in state["plan_steps"])
    hist = state.get("conversation_history", "").strip()
    hist_block = f"\n\nPrior Conversation Turns:\n{hist}" if hist else ""
    feedback = state.get("verify_feedback", "").strip()
    retry_block = (
        f"\n\nPREVIOUS VERIFICATION FAILED (Attempt {state.get('retry_count', 0)}). "
        f"Fix these issues:\n{feedback}"
        if feedback
        else ""
    )
    return (
        f"Objective: {state['objective']}\n\nPlan:\n{steps_txt}"
        f"{hist_block}{retry_block}\n\nContext:\n{state['context_text']}"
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
