"""Progressive Context Disclosure Engine with ranked AST symbol maps & budget guards."""

from pathlib import Path

from aria.application.context.repo_ranker import build_ranked_repo_map
from aria.domain.dlp import is_sensitive_file_path, redact_secrets
from aria.domain.entities import AgentRole, ContextSlice
from aria.domain.ports import MemoryStorePort

_RULE_FILES = ("AGENTS.md", "ARIA.md", "CLAUDE.md", ".cursorrules")


def resolve_context_budget(strict_local_only: bool = False) -> int:
    """Use compact 18K budget for strict local models, or high-capacity 42K for cloud models."""
    return 18000 if strict_local_only else 42000


def build_repo_map(
    repo_root: Path, max_files: int = 55, max_chars: int = 6000, objective: str = ""
) -> str:
    """Compatibility wrapper forwarding to relevance-ranked repo map builder."""
    return build_ranked_repo_map(repo_root, objective=objective, max_files=max_files, max_chars=max_chars)


class ContextEngine:
    """Assembles bounded, inspectable context per agent role instead of context flooding."""

    def __init__(
        self, memory_store: MemoryStorePort | None = None, default_budget_chars: int = 36000
    ) -> None:
        self._memory = memory_store
        self._budget_chars = default_budget_chars

    async def build_context(
        self,
        mission_id: str,
        workspace_id: str,
        worktree_path: Path,
        objective: str,
        role: AgentRole,
    ) -> tuple[str, ContextSlice]:
        sections: list[str] = []
        rules_loaded: list[str] = []
        attached_files: list[str] = []
        budget = self._budget_chars

        for rule_name in _RULE_FILES:
            p = worktree_path / rule_name
            if p.is_file():
                rules_loaded.append(rule_name)
                txt = p.read_text(encoding="utf-8", errors="ignore")[:2400]
                sections.append(f"## Project Rules ({rule_name})\n{txt}")

        map_files, map_chars = (80, 9500) if budget >= 30000 else (55, 6000)
        repo_map = build_ranked_repo_map(
            worktree_path, max_files=map_files, max_chars=map_chars, objective=objective
        )
        if repo_map:
            sections.append(f"## Ranked Repository Map\n{repo_map}")

        memory_hits = 0
        if self._memory is not None:
            try:
                memories = await self._memory.hybrid_search(workspace_id, objective, limit=4)
                memory_hits = len(memories)
                if memories:
                    mem_txt = "\n".join(f"- [{m.title}] {m.content[:320]}" for m in memories)
                    sections.append(f"## Verified Project Memory\n{mem_txt}")
            except Exception:
                memory_hits = 0

        root = worktree_path.resolve()
        for token in objective.split():
            clean = token.strip("`\"'.,;:()[]")
            if "/" in clean or "." in clean:
                if is_sensitive_file_path(clean):
                    continue
                candidate = (root / clean).resolve()
                if (
                    candidate.is_relative_to(root)
                    and candidate.is_file()
                    and candidate.stat().st_size < 60_000
                ):
                    attached_files.append(clean)
                    snippet = candidate.read_text(encoding="utf-8", errors="ignore")[:4500]
                    sections.append(f"## Relevant File ({clean})\n{snippet}")
                    if len(attached_files) >= 6:
                        break

        combined = redact_secrets("\n\n".join(sections))
        if len(combined) > budget:
            combined = combined[:budget] + "\n...[context truncated to budget]"

        manifest = ContextSlice(
            mission_id=mission_id,
            role=role,
            rules_loaded=tuple(rules_loaded),
            repo_map_chars=len(repo_map),
            memory_hits=memory_hits,
            attached_files=tuple(attached_files),
            total_chars=len(combined),
            budget_chars=budget,
        )
        return combined, manifest
