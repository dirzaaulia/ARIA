"""Stateful LangGraph orchestration engine: Context -> Plan -> Hybrid Execute -> Verify -> Review."""

import logging
import time
from pathlib import Path
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from aria.application.context.context_engine import ContextEngine
from aria.application.orchestration.graph_nodes import (
    build_execution_prompt,
    build_plan_approval,
    build_verified_lesson,
    cancel_active_session,
    compute_verify_outcome,
    execute_hybrid_gateways,
    manifest_to_payload,
    route_after_approval,
    route_after_review,
    route_after_verify,
    select_execution_role,
)
from aria.application.orchestration.graph_state import MissionGraphState as MissionGraphState
from aria.application.orchestration.strategies import OrchestrationStrategy
from aria.application.orchestration.swarm_runner import (
    execute_review_step,
    prepare_execution_prompt_and_recon,
)
from aria.application.quality.quality_gate import QualityGateService
from aria.domain.entities import AgentRole, ExecutionMode
from aria.domain.events import DomainEvent, EventKind
from aria.domain.policies import SafetyPolicyEngine
from aria.domain.ports import (
    AgentGatewayPort,
    ApprovalCallback,
    ApprovalPort,
    EventBusPort,
    LLMRouterPort,
    MemoryStorePort,
    TelemetryPort,
)

logger = logging.getLogger("aria.langgraph")


class LangGraphOrchestrator:
    """Compiles and executes Mission workflows using LangGraph + Postgres Checkpointer."""

    def __init__(
        self,
        checkpointer: BaseCheckpointSaver[Any],
        context_engine: ContextEngine,
        strategy: OrchestrationStrategy,
        agent_gateway: AgentGatewayPort,
        llm_router: LLMRouterPort,
        quality_gate: QualityGateService,
        approvals: ApprovalPort,
        event_bus: EventBusPort,
        telemetry: TelemetryPort,
        memory: MemoryStorePort | None = None,
        permission_waiter: ApprovalCallback | None = None,
        native_agent: AgentGatewayPort | None = None,
    ) -> None:
        self._context = context_engine
        self._strategy = strategy
        self._agent = agent_gateway
        self._native = native_agent
        self._llm = llm_router
        self._quality = quality_gate
        self._approvals = approvals
        self._bus = event_bus
        self._telemetry = telemetry
        self._memory = memory
        self._wait_permission = permission_waiter
        self._active_sessions: dict[str, tuple[AgentGatewayPort, str]] = {}
        self._graph = self._build_graph().compile(checkpointer=checkpointer)

    async def cancel_mission_agent(self, mission_id: str) -> None:
        await cancel_active_session(self._active_sessions, mission_id)

    def _build_graph(self) -> StateGraph[MissionGraphState]:
        g: StateGraph[MissionGraphState] = StateGraph(MissionGraphState)
        for name, fn in [
            ("context", self._context_node),
            ("plan", self._plan_node),
            ("approval_gate", self._approval_gate_node),
            ("execute", self._execute_node),
            ("verify", self._verify_node),
            ("review", self._review_node),
        ]:
            g.add_node(name, fn)
        g.add_edge(START, "context")
        g.add_edge("context", "plan")
        g.add_edge("plan", "approval_gate")
        g.add_conditional_edges("approval_gate", route_after_approval, {"execute": "execute", END: END})
        g.add_edge("execute", "verify")
        g.add_conditional_edges("verify", route_after_verify, {"execute": "execute", "review": "review"})
        g.add_conditional_edges("review", route_after_review, {"execute": "execute", END: END})
        return g

    async def _emit(
        self, msn: str, kind: EventKind, payload: dict[str, Any], role: str | None = None
    ) -> None:
        await self._bus.publish(DomainEvent(mission_id=msn, kind=kind, agent_role=role, payload=payload))

    async def _span(self, msn: str, name: str, attrs: dict[str, Any], t0: float) -> None:
        await self._telemetry.record_span(msn, name, attrs, (time.perf_counter() - t0) * 1000)

    async def _context_node(self, state: MissionGraphState) -> dict[str, Any]:
        t0 = time.perf_counter()
        ctx_text, m = await self._context.build_context(
            state["mission_id"], state["workspace_id"], Path(state["worktree_path"]),
            state["objective"], AgentRole.IMPLEMENTER,
        )
        payload = manifest_to_payload(m)
        await self._emit(state["mission_id"], EventKind.CONTEXT_BUILT, payload)
        await self._span(state["mission_id"], "graph.context", {"total_chars": payload["total_chars"]}, t0)
        return {"context_text": ctx_text}

    async def _plan_node(self, state: MissionGraphState) -> dict[str, Any]:
        t0, mode = time.perf_counter(), ExecutionMode(state["mode"])
        roles = self._strategy.select_roles(state["objective"], mode)
        steps = await self._strategy.draft_plan(state["objective"], state.get("context_text", ""), mode)
        await self._emit(
            state["mission_id"], EventKind.PLAN_CREATED,
            {"mode": mode.value, "steps": steps, "roles": [r.value for r in roles]},
        )
        await self._span(state["mission_id"], "graph.plan", {"mode": mode.value}, t0)
        return {"plan_steps": steps}

    async def _approval_gate_node(self, state: MissionGraphState) -> dict[str, Any]:
        safety = SafetyPolicyEngine.evaluate_command(state["objective"])
        if not safety.allowed:
            return {"approved": False, "agent_output": f"Blocked by safety policy: {safety.reason}"}
        if state["mode"] != ExecutionMode.MISSION.value and not safety.requires_approval:
            return {"approved": True}
        apr_id = f"apr-{state['mission_id']}-plan"
        if await self._approvals.get_approval(apr_id) is None:
            req = build_plan_approval(state, apr_id, safety)
            await self._approvals.create_approval(req)
            await self._emit(
                state["mission_id"], EventKind.APPROVAL_REQUIRED,
                {"approval_id": req.id, "title": req.title, "details": req.details},
            )
        decision = interrupt({"approval_id": apr_id, "title": "Approve execution plan"})
        ok = bool(decision.get("approved", False)) if isinstance(decision, dict) else bool(decision)
        return {"approved": ok, "agent_output": "" if ok else "Rejected at human approval gate."}

    async def _execute_node(self, state: MissionGraphState) -> dict[str, Any]:
        t0, role = time.perf_counter(), select_execution_role(state["objective"])
        await self._emit(
            state["mission_id"],
            EventKind.AGENT_STARTED,
            {
                "worktree": state["worktree_path"],
                "retry": state.get("retry_count", 0),
                "engine": state.get("engine", "auto"),
            },
            role=role.value,
        )
        prompt, brief = await prepare_execution_prompt_and_recon(
            self._llm, state, self._emit, build_execution_prompt
        )
        executed = await execute_hybrid_gateways(
            acp=self._agent, native=self._native, state=state, prompt=prompt, role=role,
            publish=self._bus.publish, wait_permission=self._wait_permission,
            active_sessions=self._active_sessions,
        )
        if executed is not None:
            engine_used, res = executed
            await self._span(state["mission_id"], f"graph.execute.{engine_used}", {"role": role.value}, t0)
            return {
                "agent_output": res.content, "files_modified": list(res.files_modified),
                "execution_applied": True, "engine_used": engine_used,
                "swarm_brief": brief, "review_needs_fix": False,
            }
        sys_p = f"You are A.R.I.A. {role.value} on {state['worktree_path']}. Provide concrete code."
        llm_res = await self._llm.complete(system=sys_p, prompt=prompt, role=role)
        await self._span(
            state["mission_id"], "graph.execute.llm",
            {"provider": llm_res.get("provider"), "model": llm_res.get("model")}, t0,
        )
        return {
            "agent_output": str(llm_res.get("content", "")), "files_modified": [],
            "execution_applied": False, "engine_used": "llm-text",
            "swarm_brief": brief, "review_needs_fix": False,
        }

    async def _verify_node(self, state: MissionGraphState) -> dict[str, Any]:
        t0 = time.perf_counter()
        needs_exec = state["mode"] in (ExecutionMode.MISSION.value, ExecutionMode.TEAM.value)
        if needs_exec and not state.get("execution_applied", False):
            msg = "Coding mission requires ACP or Native tool execution; text-only fallback rejected."
            chk = {"passed": False, "checks": ["execution_gate"], "summary": msg}
            await self._emit(state["mission_id"], EventKind.QUALITY_CHECKED, chk)
            await self._span(state["mission_id"], "graph.verify", {"passed": False}, t0)
            return {"quality_passed": False, "quality_summary": msg, "verify_feedback": ""}
        verdict = await self._quality.evaluate(Path(state["worktree_path"]), state["objective"])
        chk_pay = {"passed": verdict.passed, "checks": list(verdict.checks_run), "summary": verdict.summary}
        await self._emit(state["mission_id"], EventKind.QUALITY_CHECKED, chk_pay)
        await self._span(state["mission_id"], "graph.verify", {"passed": verdict.passed}, t0)
        out = compute_verify_outcome(state, verdict.passed, verdict.summary)
        if "retry_count" in out:
            retry_pay = {
                "attempt": out["retry_count"],
                "max_retries": state.get("max_retries", 2),
                "summary": verdict.summary,
            }
            await self._emit(state["mission_id"], EventKind.QUALITY_RETRY, retry_pay)
            return out
        if verdict.passed and self._memory and state.get("agent_output"):
            await self._memory.save_finding(
                state["workspace_id"],
                title=f"Mission {state['mission_id']}: {state['objective'][:80]}",
                content=build_verified_lesson(state, verdict.summary),
                tags=(state["mode"], "verified"),
            )
        return out

    async def _review_node(self, state: MissionGraphState) -> dict[str, Any]:
        team_mod = state["mode"] == ExecutionMode.TEAM.value and bool(state.get("files_modified"))
        if not (state["mode"] == ExecutionMode.MISSION.value or team_mod):
            return {"review_notes": "", "review_needs_fix": False}
        t0 = time.perf_counter()
        ws = getattr(self._quality, "_workspace", None)
        out = await execute_review_step(self._llm, ws, state, self._emit)
        await self._span(
            state["mission_id"], "graph.review", {"has_notes": bool(out.get("review_notes"))}, t0
        )
        return out

    async def run(self, initial: MissionGraphState) -> tuple[dict[str, Any], bool]:
        cfg: RunnableConfig = {"configurable": {"thread_id": initial["mission_id"]}}
        out = await self._graph.ainvoke(initial, config=cfg)
        snap = await self._graph.aget_state(cfg)
        return out, bool(snap and snap.next)

    async def resume(self, mission_id: str, approved: bool) -> tuple[dict[str, Any], bool]:
        cfg: RunnableConfig = {"configurable": {"thread_id": mission_id}}
        out = await self._graph.ainvoke(Command(resume={"approved": approved}), config=cfg)
        snap = await self._graph.aget_state(cfg)
        return out, bool(snap and snap.next)
