"""Dynamic execution strategies and role selection based on task complexity."""

from aria.domain.entities import AgentRole, ExecutionMode
from aria.domain.policies import SafetyPolicyEngine
from aria.domain.ports import LLMRouterPort


class OrchestrationStrategy:
    """Selects ExecutionMode and builds focused multi-role plans at $0 cost."""

    def __init__(self, llm: LLMRouterPort) -> None:
        self._llm = llm

    def resolve_mode(self, objective: str, requested: ExecutionMode) -> ExecutionMode:
        return SafetyPolicyEngine.classify_execution_mode(objective, requested)

    def select_roles(self, objective: str, mode: ExecutionMode) -> list[AgentRole]:
        lowered = objective.lower()
        is_android = any(k in lowered for k in ("android", "kotlin", "compose", "gradle", "kmp", "loottrack"))
        primary = AgentRole.ANDROID_SPECIALIST if is_android else AgentRole.IMPLEMENTER

        if mode == ExecutionMode.DIRECT:
            return [primary]
        if mode == ExecutionMode.TEAM:
            return [AgentRole.PLANNER, primary, AgentRole.CODE_REVIEWER]
        return [
            AgentRole.PLANNER,
            AgentRole.RESEARCHER,
            primary,
            AgentRole.TEST_ENGINEER,
            AgentRole.SECURITY_REVIEWER,
        ]

    async def draft_plan(self, objective: str, context_summary: str, mode: ExecutionMode) -> list[str]:
        if mode == ExecutionMode.DIRECT:
            return [f"Execute directly: {objective[:120]}"]
        try:
            res = await self._llm.complete(
                system=(
                    "You are an Engineering Architect. Output 3 to 5 crisp, "
                    "numbered actionable implementation steps. No markdown fluff."
                ),
                prompt=f"Task: {objective}\n\nContext Preview:\n{context_summary[:2500]}",
                role=AgentRole.PLANNER,
            )
            lines = [
                ln.strip().lstrip("0123456789.-) ")
                for ln in str(res.get("content", "")).splitlines()
                if ln.strip()
            ]
            return lines[:5] if lines else [f"Plan & implement: {objective[:120]}"]
        except Exception:
            return [
                "Inspect repository rules and target symbols",
                f"Implement changes for: {objective[:100]}",
                "Run automated quality verification and diff review",
            ]
