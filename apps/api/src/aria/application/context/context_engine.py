"""Progressive Context Disclosure Engine with AST symbol maps & budget guards."""

from pathlib import Path

from aria.domain.entities import AgentRole, ContextSlice
from aria.domain.ports import MemoryStorePort

_IGNORED_DIRS = {
    ".git",
    ".gradle",
    ".idea",
    "build",
    "node_modules",
    ".venv",
    ".next",
    "__pycache__",
    ".aria-worktrees",
}
_CODE_EXTS = {".py", ".kt", ".kts", ".ts", ".tsx", ".js", ".java", ".swift"}
_RULE_FILES = ("AGENTS.md", "ARIA.md", "CLAUDE.md", ".cursorrules")


def build_repo_map(repo_root: Path, max_files: int = 35, max_chars: int = 4000) -> str:
    """Builds a compact structural file & top-level symbol overview without dumping whole files."""
    if not repo_root.exists():
        return ""
    lines: list[str] = []
    scanned = 0
    for path in sorted(repo_root.rglob("*")):
        if scanned >= max_files:
            break
        if any(part in _IGNORED_DIRS for part in path.parts) or not path.is_file():
            continue
        if path.suffix not in _CODE_EXTS:
            continue
        scanned += 1
        rel = path.relative_to(repo_root).as_posix()
        symbols: list[str] = []
        try:
            for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines()[:160]:
                st = raw.strip()
                if st.startswith(
                    (
                        "class ",
                        "def ",
                        "async def ",
                        "interface ",
                        "fun ",
                        "object ",
                        "export function ",
                        "export class ",
                    )
                ):
                    symbols.append(st.split("{")[0].split(":")[0].strip()[:70])
                    if len(symbols) >= 6:
                        break
        except Exception:
            pass
        if symbols:
            lines.append(f"- {rel}: {', '.join(symbols)}")
        else:
            lines.append(f"- {rel}")
    out = "\n".join(lines)
    return out[:max_chars]


class ContextEngine:
    """Assembles bounded, inspectable context per agent role instead of context flooding."""

    def __init__(
        self, memory_store: MemoryStorePort | None = None, default_budget_chars: int = 12000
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

        # 1. Load project rules progressively
        for rule_name in _RULE_FILES:
            p = worktree_path / rule_name
            if p.is_file():
                rules_loaded.append(rule_name)
                txt = p.read_text(encoding="utf-8", errors="ignore")[:2200]
                sections.append(f"## Project Rules ({rule_name})\n{txt}")

        # 2. Structural codebase map (never full dump)
        repo_map = build_repo_map(worktree_path)
        if repo_map:
            sections.append(f"## Repository Map\n{repo_map}")

        # 3. Verified hybrid memory recall ($0 FastEmbed + pgvector + tsvector)
        memory_hits = 0
        if self._memory is not None:
            try:
                memories = await self._memory.hybrid_search(workspace_id, objective, limit=4)
                memory_hits = len(memories)
                if memories:
                    mem_txt = "\n".join(f"- [{m.title}] {m.content[:280]}" for m in memories)
                    sections.append(f"## Verified Project Memory\n{mem_txt}")
            except Exception:
                memory_hits = 0

        # 4. Mentioned files in objective (explicit relevance)
        for token in objective.split():
            clean = token.strip("`\"'.,;:()[]")
            if "/" in clean or "." in clean:
                candidate = worktree_path / clean
                if candidate.is_file() and candidate.stat().st_size < 40_000:
                    attached_files.append(clean)
                    snippet = candidate.read_text(encoding="utf-8", errors="ignore")[:2500]
                    sections.append(f"## Relevant File ({clean})\n{snippet}")
                    if len(attached_files) >= 3:
                        break

        combined = "\n\n".join(sections)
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
