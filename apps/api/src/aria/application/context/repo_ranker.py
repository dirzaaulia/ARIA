"""Relevance-ranked & monorepo-balanced AST repo map builder ($0)."""

import re
import subprocess
from pathlib import Path

from aria.application.context.ast_mapper import extract_ast_symbols

_IGNORED_DIRS = frozenset(
    {
        ".git",
        ".gradle",
        ".idea",
        "build",
        "node_modules",
        ".venv",
        ".next",
        "__pycache__",
        ".aria-worktrees",
        ".aria-artifacts",
    }
)
_CODE_EXTS = frozenset({".py", ".kt", ".kts", ".ts", ".tsx", ".js", ".java", ".swift"})
_GRADLE_INCLUDE_RE = re.compile(r'include\(([^)]+)\)')


def _dirty_paths(repo_root: Path) -> set[str]:
    if not (repo_root / ".git").exists():
        return set()
    try:
        res = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if res.returncode != 0:
            return set()
        out: set[str] = set()
        for ln in res.stdout.splitlines():
            part = ln[3:].strip().strip('"')
            if " -> " in part:
                part = part.split(" -> ")[-1].strip('"')
            if part:
                out.add(part.replace("\\", "/"))
        return out
    except Exception:
        return set()


def _gradle_modules(repo_root: Path) -> list[str]:
    for fname in ("settings.gradle.kts", "settings.gradle"):
        sf = repo_root / fname
        if sf.is_file():
            txt = sf.read_text(encoding="utf-8", errors="ignore")
            mods: list[str] = []
            for m in _GRADLE_INCLUDE_RE.finditer(txt):
                for item in re.findall(r'["\']([^"\']+)["\']', m.group(1)):
                    mods.append(item)
            if not mods:
                mods = re.findall(r'include\s+["\']([^"\']+)["\']', txt)
            return mods[:20]
    return []


def build_ranked_repo_map(
    repo_root: Path,
    objective: str = "",
    max_files: int = 55,
    max_chars: int = 6000,
) -> str:
    """Scores codebase files by objective relevance, git status & monorepo coverage."""
    if not repo_root.exists():
        return ""
    keywords = {tok.lower() for tok in re.findall(r"[A-Za-z0-9_]{3,}", objective)}
    dirty = _dirty_paths(repo_root)
    candidates: list[tuple[Path, str]] = []
    for path in sorted(repo_root.rglob("*")):
        if len(candidates) >= 500:
            break
        if any(part in _IGNORED_DIRS for part in path.parts) or not path.is_file():
            continue
        if path.suffix.lower() not in _CODE_EXTS:
            continue
        candidates.append((path, path.relative_to(repo_root).as_posix()))

    bucket_counts: dict[str, int] = {}
    scored: list[tuple[float, str, Path]] = []
    for path, rel in candidates:
        parts = rel.split("/")
        bucket = "/".join(parts[:2]) if len(parts) > 2 else parts[0]
        seen_in_bucket = bucket_counts.get(bucket, 0)
        bucket_counts[bucket] = seen_in_bucket + 1

        rel_low = rel.lower()
        score = 4.0 if rel in dirty else 0.0
        score += sum(5.0 for kw in keywords if kw in rel_low)
        if seen_in_bucket < 6:
            score += 3.0 - (seen_in_bucket * 0.3)
        if "/tests/" in f"/{rel_low}" or rel_low.endswith(".test.tsx"):
            score -= 0.5
        scored.append((score, rel, path))

    scored.sort(key=lambda item: (-item[0], item[1]))
    lines: list[str] = []
    if mods := _gradle_modules(repo_root):
        lines.append(f"Gradle Modules: {', '.join(mods)}")
    for _score, rel, path in scored[:max_files]:
        symbols = extract_ast_symbols(path, max_symbols=6)
        lines.append(f"- {rel}: {', '.join(symbols)}" if symbols else f"- {rel}")
    return "\n".join(lines)[:max_chars]
