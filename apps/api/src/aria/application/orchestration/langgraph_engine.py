"""Stateful LangGraph orchestration engine with PostgreSQL checkpointing and interrupt() gates."""

import logging
import time
from pathlib import Path
from typing import Any, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from aria.application.context.context_engine import ContextEngine
from aria.application.orchestration.strategies import OrchestrationStrategy
from aria.application.quality.quality_gate import QualityGateService
from aria.domain.entities import AgentRole, ApprovalRequest, ApprovalStatus, ExecutionMode
from aria.domain.events import DomainEvent, EventKind
from aria.domain.policies import SafetyPolicyEngine
from aria.domain.ports import (
    AgentGatewayPort,
    ApprovalPort,
    EventBusPort,
    LLMRouterPort,
    MemoryStorePort,
    TelemetryPort,
)

logger = logging.getLogger("aria.langgraph")


class MissionGraphState(TypedDict):
    mission_id: str
    workspace_id: str
    worktree_path: str
    objective: str
    mode: str
    plan_steps: list[str]
    context_text: str
    agent_output: str
    files_modified: list[str]
    quality_passed: bool
    quality_summary: str
    approved: bool


def _route_after_approval(state: MissionGraphState) -> str:
    return "execute" if state.get("approved", True) else END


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
        permission_waiter: Any = None,
    ) -> None:
        self._context = context_engine
        self._strategy = strategy
        self._agent = agent_gateway
        self._llm = llm_router
        self._quality = quality_gate
        self._approvals = approvals
        self._bus = event_bus
        self._telemetry = telemetry
        self._memory = memory
        self._wait_permission = permission_waiter
        self._graph = self._build_graph().compile(checkpointer=checkpointer)

    def _build_graph(self) -> StateGraph[MissionGraphState]:
        builder: StateGraph[MissionGraphState] = StateGraph(MissionGraphState)
        builder.add_node("plan", self._plan_node)
        builder.add_node("context", self._context_node)
        builder.add_node("approval_gate", self._approval_gate_node)
        builder.add_node("execute", self._execute_node)
        builder.add_node("verify", self._verify_node)

        builder.add_edge(START, "plan")
        builder.add_edge("plan", "context")
        builder.add_edge("context", "approval_gate")
        builder.add_conditional_edges(
            "approval_gate", _route_after_approval, {"execute": "execute", END: END}
        )
        builder.add_edge("execute", "verify")
        builder.add_edge("verify", END)
        return builder

    async def _plan_node(self, state: MissionGraphState) -> dict[str, Any]:
        t0 = time.perf_counter()
        mode = ExecutionMode(state["mode"])
        roles = self._strategy.select_roles(state["objective"], mode)
        steps = await self._strategy.draft_plan(state["objective"], "", mode)
        await self._bus.publish(
            DomainEvent(
                mission_id=state["mission_id"],
                kind=EventKind.PLAN_CREATED,
                payload={"mode": mode.value, "steps": steps, "roles": [r.value for r in roles]},
            )
        )
        await self._telemetry.record_span(
            state["mission_id"], "graph.plan", {"mode": mode.value}, (time.perf_counter() - t0) * 1000
        )
        return {"plan_steps": steps}

    async def _context_node(self, state: MissionGraphState) -> dict[str, Any]:
        t0 = time.perf_counter()
        ctx_text, m = await self._context.build_context(
            state["mission_id"],
            state["workspace_id"],
            Path(state["worktree_path"]),
            state["objective"],
            AgentRole.IMPLEMENTER,
        )
        payload = {
            "rules_loaded": list(m.rules_loaded),
            "repo_map_chars": m.repo_map_chars,
            "memory_hits": m.memory_hits,
            "attached_files": list(m.attached_files),
            "total_chars": m.total_chars,
            "budget_chars": m.budget_chars,
        }
        await self._bus.publish(
            DomainEvent(mission_id=state["mission_id"], kind=EventKind.CONTEXT_BUILT, payload=payload)
        )
        await self._telemetry.record_span(
            state["mission_id"],
            "graph.context",
            {"total_chars": m.total_chars},
            (time.perf_counter() - t0) * 1000,
        )
        return {"context_text": ctx_text}

    async def _approval_gate_node(self, state: MissionGraphState) -> dict[str, Any]:
        safety = SafetyPolicyEngine.evaluate_command(state["objective"])
        needs_gate = state["mode"] == ExecutionMode.MISSION.value or safety.requires_approval
        if not needs_gate:
            return {"approved": True}

        apr_id = f"apr-{state['mission_id']}-plan"
        existing = await self._approvals.get_approval(apr_id)
        if existing is None:
            req = ApprovalRequest(
                id=apr_id,
                mission_id=state["mission_id"],
                action_type="mission_plan_execution",
                title="Approve execution plan before modifying isolated worktree",
                details={
                    "steps": state["plan_steps"],
                    "reason": safety.reason,
                    "worktree": state["worktree_path"],
                },
                risk_level=safety.risk_level if safety.requires_approval else "medium",
                status=ApprovalStatus.PENDING,
            )
            await self._approvals.create_approval(req)
            await self._bus.publish(
                DomainEvent(
                    mission_id=state["mission_id"],
                    kind=EventKind.APPROVAL_REQUIRED,
                    payload={"approval_id": req.id, "title": req.title, "details": req.details},
                )
            )
        decision = interrupt({"approval_id": apr_id, "title": "Approve execution plan"})
        approved = bool(decision.get("approved", False)) if isinstance(decision, dict) else bool(decision)
        return {"approved": approved, "agent_output": "" if approved else "Rejected at human approval gate."}

    async def _execute_node(self, state: MissionGraphState) -> dict[str, Any]:
        t0 = time.perf_counter()
        low = state["objective"].lower()
        role = AgentRole.ANDROID_SPECIALIST if "android" in low else AgentRole.IMPLEMENTER
        await self._bus.publish(
            DomainEvent(
                mission_id=state["mission_id"],
                kind=EventKind.AGENT_STARTED,
                agent_role=role.value,
                payload={"worktree": state["worktree_path"]},
            )
        )
        steps_txt = "\n".join(f"- {s}" for s in state["plan_steps"])
        prompt = f"Objective: {state['objective']}\n\nPlan:\n{steps_txt}\n\nContext:\n{state['context_text']}"
        caps = await self._agent.discover()
        if caps.available:
            sid = await self._agent.start_session(Path(state["worktree_path"]), role)
            try:

                async def _perm(req: ApprovalRequest) -> bool:
                    return await self._wait_permission(req) if self._wait_permission else False

                res = await self._agent.run_task(
                    sid, prompt, role, self._bus.publish, _perm, state["mission_id"]
                )
            finally:
                await self._agent.close_session(sid)
            if res.success:
                ms = (time.perf_counter() - t0) * 1000
                await self._telemetry.record_span(
                    state["mission_id"], "graph.execute.acp", {"role": role.value}, ms
                )
                return {"agent_output": res.content, "files_modified": list(res.files_modified)}

        sys_prompt = (
            f"You are A.R.I.A. {role.value} on {state['worktree_path']}. Provide concrete code & analysis."
        )
        llm_res = await self._llm.complete(system=sys_prompt, prompt=prompt, role=role)
        span_attrs = {"provider": llm_res.get("provider"), "model": llm_res.get("model")}
        await self._telemetry.record_span(
            state["mission_id"], "graph.execute.llm", span_attrs, (time.perf_counter() - t0) * 1000
        )
        return {"agent_output": str(llm_res.get("content", "")), "files_modified": []}

    async def _verify_node(self, state: MissionGraphState) -> dict[str, Any]:
        t0 = time.perf_counter()
        verdict = await self._quality.evaluate(Path(state["worktree_path"]), state["objective"])
        payload = {"passed": verdict.passed, "checks": list(verdict.checks_run), "summary": verdict.summary}
        await self._bus.publish(
            DomainEvent(mission_id=state["mission_id"], kind=EventKind.QUALITY_CHECKED, payload=payload)
        )
        await self._telemetry.record_span(
            state["mission_id"], "graph.verify", {"passed": verdict.passed}, (time.perf_counter() - t0) * 1000
        )
        if verdict.passed and self._memory and state.get("agent_output"):
            await self._memory.save_finding(
                state["workspace_id"],
                title=f"Mission {state['mission_id']}: {state['objective'][:80]}",
                content=verdict.summary,
                tags=(state["mode"], "verified"),
            )
        return {"quality_passed": verdict.passed, "quality_summary": verdict.summary}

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
