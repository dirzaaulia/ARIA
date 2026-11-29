"""Quality Gate Coordinator validating worktree diffs and automated build/test checks."""

import re
from pathlib import Path

from aria.domain.entities import QualityVerdict
from aria.domain.ports import LLMRouterPort, VerifierPort, WorkspacePort

_VERIFY_RE = re.compile(
    r"\b(compile|build|gradle|pytest|vitest|jest|tsc|eslint|ruff|"
    r"pyright|lint|typecheck|verify|unit tests?|run tests?)\b",
    re.IGNORECASE,
)


class QualityGateService:
    """Runs automated verification checks; unified AI review happens once in LangGraph _review_node."""

    def __init__(
        self, verifier: VerifierPort, workspace_port: WorkspacePort, llm: LLMRouterPort | None = None
    ) -> None:
        self._verifier = verifier
        self._workspace = workspace_port
        self._llm = llm

    async def evaluate(self, worktree_path: Path, objective: str, stack_hint: str = "") -> QualityVerdict:
        changed = self._workspace.list_changed_files(worktree_path)
        if not changed and not _VERIFY_RE.search(objective):
            return QualityVerdict(passed=True, checks_run=(), summary="", details="")
        return await self._verifier.verify_workspace(worktree_path, stack_hint=stack_hint)
