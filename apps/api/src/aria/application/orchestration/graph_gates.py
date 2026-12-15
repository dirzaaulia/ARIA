"""Human-approval gate for mission plans (LangGraph interrupt)."""

from collections.abc import Awaitable, Callable
from typing import Any

from langgraph.types import interrupt

from aria.application.orchestration.graph_nodes import build_plan_approval
from aria.application.orchestration.graph_state import MissionGraphState
from aria.domain.entities import ExecutionMode
from aria.domain.events import EventKind
from aria.domain.policies import SafetyPolicyEngine
from aria.domain.ports import ApprovalPort

Emit = Callable[[str, EventKind, dict[str, Any]], Awaitable[None]]


async def plan_approval_gate(state: MissionGraphState, approvals: ApprovalPort, emit: Emit) -> dict[str, Any]:
    safety = SafetyPolicyEngine.evaluate_command(state["objective"])
    if not safety.allowed:
        return {"approved": False, "agent_output": f"Blocked by safety policy: {safety.reason}"}
    if state["mode"] != ExecutionMode.MISSION.value and not safety.requires_approval:
        return {"approved": True}
    apr_id = f"apr-{state['mission_id']}-plan"
    if await approvals.get_approval(apr_id) is None:
        req = build_plan_approval(state, apr_id, safety)
        await approvals.create_approval(req)
        await emit(
            state["mission_id"],
            EventKind.APPROVAL_REQUIRED,
            {"approval_id": req.id, "title": req.title, "details": req.details},
        )
    decision = interrupt({"approval_id": apr_id, "title": "Approve execution plan"})
    ok = bool(decision.get("approved", False)) if isinstance(decision, dict) else bool(decision)
    return {"approved": ok, "agent_output": "" if ok else "Rejected at human approval gate."}
