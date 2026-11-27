"""Quality Gate Coordinator combining automated build/test checks and AI code review."""

import re
from pathlib import Path

from aria.domain.entities import AgentRole, QualityVerdict
from aria.domain.ports import LLMRouterPort, VerifierPort, WorkspacePort

_VERIFY_RE = re.compile(
    r"\b(compile|build|gradle|pytest|vitest|jest|tsc|eslint|ruff|"
    r"pyright|lint|typecheck|verify|unit tests?|run tests?)\b",
    re.IGNORECASE,
)


class QualityGateService:
    """Validates diffs and build/test checks inside isolated worktree before accepting results."""

    def __init__(self, verifier: VerifierPort, workspace_port: WorkspacePort, llm: LLMRouterPort) -> None:
        self._verifier = verifier
        self._workspace = workspace_port
        self._llm = llm

    async def evaluate(self, worktree_path: Path, objective: str, stack_hint: str = "") -> QualityVerdict:
        changed = self._workspace.list_changed_files(worktree_path)
        if not changed and not _VERIFY_RE.search(objective):
            return QualityVerdict(passed=True, checks_run=(), summary="", details="")

        verdict = await self._verifier.verify_workspace(worktree_path, stack_hint=stack_hint)
        if not changed:
            return verdict

        # Summarize changed diffs cleanly for optional $0 AI Reviewer check
        diff_snips: list[str] = []
        for f in changed[:5]:
            pair = self._workspace.get_diff_pair(worktree_path, f.path)
            diff_snips.append(
                f"File: {f.path} ({f.status})\n--- Original (head)\n{pair.original[:600]}\n"
                f"+++ Modified\n{pair.modified[:900]}"
            )
        review_note = ""
        try:
            res = await self._llm.complete(
                system=(
                    "You are a concise Principal Code Reviewer. Flag bugs, "
                    "security risks, or confirm LGTM in <= 5 lines."
                ),
                prompt=f"Objective: {objective}\n\nChanges:\n" + "\n\n".join(diff_snips),
                role=AgentRole.CODE_REVIEWER,
            )
            review_note = f"\n\n[AI Reviewer ({res.get('model')})]:\n{res.get('content', '').strip()}"
        except Exception:
            review_note = ""

        return QualityVerdict(
            passed=verdict.passed,
            checks_run=verdict.checks_run,
            summary=verdict.summary,
            details=(verdict.details + review_note).strip(),
        )
