"""Read-only Git diff/status, tree-sitter AST symbol search & multi-file batch reader tools."""

import asyncio
from pathlib import Path
from typing import Any

from aria.application.context.ast_mapper import extract_ast_symbols
from aria.domain.agent_tools import ToolSpec
from aria.domain.dlp import is_sensitive_file_path, redact_secrets
from aria.infrastructure.tools.workspace_tools import resolve_in_worktree

_SKIP_DIRS = frozenset(
    {".git", ".gradle", ".idea", "build", "node_modules", ".venv", ".next", "__pycache__", ".aria-worktrees"}
)
_MAX_OUTPUT_CHARS = 7500

GIT_AST_TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="git_status",
        description="Inspect short Git branch and modified files in the isolated worktree.",
        parameters={"type": "object", "properties": {}},
        read_only=True,
    ),
    ToolSpec(
        name="git_diff",
        description="Inspect unified Git diff inside the worktree (optionally for one path or staged).",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "default": ""},
                "staged": {"type": "boolean", "default": False},
                "stat_only": {"type": "boolean", "default": False},
            },
        },
        read_only=True,
    ),
    ToolSpec(
        name="find_symbol",
        description="Find classes, functions, methods, and AST symbols across worktree source files.",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "subpath": {"type": "string", "default": ""},
                "max_results": {"type": "integer", "default": 35},
            },
            "required": ["query"],
        },
        read_only=True,
    ),
    ToolSpec(
        name="read_files_batch",
        description="Read up to 6 worktree files in a single tool call (DLP-safe, line-numbered).",
        parameters={
            "type": "object",
            "properties": {
                "paths": {"type": "array", "items": {"type": "string"}},
                "max_lines_per_file": {"type": "integer", "default": 120},
            },
            "required": ["paths"],
        },
        read_only=True,
    ),
)


async def _run_git(cwd: Path, *args: str) -> str:
    proc = await asyncio.create_subprocess_exec(
        "git",
        *args,
        cwd=str(cwd),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    out, _ = await asyncio.wait_for(proc.communicate(), timeout=15.0)
    txt = redact_secrets(out.decode(errors="ignore").strip())
    return txt[:_MAX_OUTPUT_CHARS] if txt else "(clean / no output)"


def _exec_find_symbol(cwd: Path, args: dict[str, Any]) -> str:
    query = str(args.get("query", "")).strip()
    if not query:
        return "Query cannot be empty."
    root = resolve_in_worktree(cwd, str(args.get("subpath", "") or "."))
    limit = max(1, min(int(args.get("max_results", 35)), 60))
    ql = query.lower()
    hits: list[str] = []
    for p in sorted(root.rglob("*")):
        if len(hits) >= limit:
            break
        if not p.is_file() or any(part in _SKIP_DIRS for part in p.parts) or is_sensitive_file_path(str(p)):
            continue
        rel = p.relative_to(cwd.resolve()).as_posix()
        symbols = extract_ast_symbols(p, max_symbols=16)
        matched_syms = [s for s in symbols if ql in s.lower()]
        if matched_syms:
            hits.append(f"{rel}: symbols={', '.join(matched_syms)}")
            continue
        if p.stat().st_size <= 160_000 and p.suffix.lower() in {
            ".py",
            ".ts",
            ".tsx",
            ".js",
            ".kt",
            ".kts",
            ".java",
            ".swift",
        }:
            for idx, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                stripped = line.strip()
                if ql in stripped.lower() and stripped.startswith(
                    ("def ", "async def ", "class ", "export ", "function ", "fun ", "interface ")
                ):
                    hits.append(f"{rel}:{idx}: {redact_secrets(stripped[:140])}")
                    break
    return "\n".join(hits)[:_MAX_OUTPUT_CHARS] or f"No symbols matched '{query}'."


def _exec_read_batch(cwd: Path, args: dict[str, Any]) -> str:
    raw_paths = [str(p) for p in (args.get("paths") or [])[:6] if str(p).strip()]
    if not raw_paths:
        return "No paths provided."
    cap = max(10, min(int(args.get("max_lines_per_file", 120)), 200))
    sections: list[str] = []
    for raw in raw_paths:
        target = resolve_in_worktree(cwd, raw)
        rel = target.relative_to(cwd.resolve()).as_posix()
        if is_sensitive_file_path(rel):
            sections.append(f"=== {rel} ===\n[Blocked by DLP policy]")
            continue
        if not target.is_file():
            sections.append(f"=== {rel} ===\n[File not found]")
            continue
        lines = target.read_text(encoding="utf-8", errors="ignore").splitlines()[:cap]
        body = "\n".join(f"{i}: {redact_secrets(ln)}" for i, ln in enumerate(lines, 1))
        sections.append(f"=== {rel} ({len(lines)} lines shown) ===\n{body}")
    return "\n\n".join(sections)[:_MAX_OUTPUT_CHARS]


async def execute_git_ast_tool(name: str, args: dict[str, Any], cwd: Path) -> str:
    if name == "git_status":
        return await _run_git(cwd, "status", "--short", "--branch")
    if name == "git_diff":
        cmd = ["diff"]
        if bool(args.get("staged", False)):
            cmd.append("--cached")
        if bool(args.get("stat_only", False)):
            cmd.append("--stat")
        raw_path = str(args.get("path", "")).strip()
        if raw_path:
            target = resolve_in_worktree(cwd, raw_path)
            rel = target.relative_to(cwd.resolve()).as_posix()
            if is_sensitive_file_path(rel):
                return f"Blocked by DLP policy: git diff forbidden for sensitive file ({raw_path})"
            cmd.extend(["--", rel])
        return await _run_git(cwd, *cmd)
    if name == "find_symbol":
        return await asyncio.to_thread(_exec_find_symbol, cwd, args)
    if name == "read_files_batch":
        return await asyncio.to_thread(_exec_read_batch, cwd, args)
    raise ValueError(f"Unknown git/ast tool: {name}")
