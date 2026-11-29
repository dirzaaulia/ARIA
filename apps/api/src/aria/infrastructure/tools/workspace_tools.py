"""Worktree-jailed core coding tool calls: file read/edit/write, grep, glob & shell."""

import asyncio
import re
import shutil
import sys
import uuid
from pathlib import Path
from typing import Any

from aria.domain.agent_tools import ToolSpec
from aria.domain.entities import ApprovalRequest
from aria.domain.policies import SafetyPolicyEngine
from aria.domain.ports import ApprovalCallback

_SKIP_DIRS = frozenset(
    {".git", ".gradle", ".idea", "build", "node_modules", ".venv", ".next", "__pycache__", ".aria-worktrees"}
)
_MAX_FILE_BYTES = 2 * 1024 * 1024

WORKSPACE_TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="read_file",
        description="Read a UTF-8 file inside the worktree with 1-based line numbers.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "start_line": {"type": "integer", "default": 1},
                "end_line": {"type": "integer", "default": 200},
            },
            "required": ["path"],
        },
        read_only=True,
    ),
    ToolSpec(
        name="edit_file",
        description="Surgical search-and-replace edit on an existing file inside the worktree.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "target": {"type": "string"},
                "replacement": {"type": "string"},
                "replace_all": {"type": "boolean", "default": False},
            },
            "required": ["path", "target", "replacement"],
        },
        read_only=False,
    ),
    ToolSpec(
        name="write_file",
        description="Create or overwrite a file inside the isolated worktree.",
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"],
        },
        read_only=False,
    ),
    ToolSpec(
        name="grep_search",
        description="Search code using regex/text pattern across worktree files.",
        parameters={
            "type": "object",
            "properties": {
                "pattern": {"type": "string"},
                "subpath": {"type": "string", "default": ""},
                "max_matches": {"type": "integer", "default": 40},
            },
            "required": ["pattern"],
        },
        read_only=True,
    ),
    ToolSpec(
        name="glob_files",
        description="List worktree files matching a glob pattern (e.g. '**/*.kt', 'src/**/*.py').",
        parameters={
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "default": "**/*"},
                "subpath": {"type": "string", "default": ""},
            },
            "required": ["pattern"],
        },
        read_only=True,
    ),
    ToolSpec(
        name="run_command",
        description="Execute a shell command inside the worktree subject to SafetyPolicyEngine & HITL.",
        parameters={
            "type": "object",
            "properties": {
                "command": {"type": "string"},
                "timeout_s": {"type": "integer", "default": 90},
            },
            "required": ["command"],
        },
        read_only=False,
    ),
)


def resolve_in_worktree(cwd: Path, raw_path: str) -> Path:
    root = cwd.resolve()
    target = (root / raw_path.strip()).resolve()
    if not target.is_relative_to(root):
        raise PermissionError(f"Path traversal outside isolated worktree is forbidden: {raw_path}")
    return target


async def _exec_grep(cwd: Path, args: dict[str, Any]) -> str:
    pattern = str(args.get("pattern", "")).strip()
    if not pattern:
        return "Empty pattern"
    root = resolve_in_worktree(cwd, str(args.get("subpath", "") or "."))
    limit = max(1, min(int(args.get("max_matches", 40)), 80))
    if rg := shutil.which("rg"):
        proc = await asyncio.create_subprocess_exec(
            rg, "--line-number", "--no-heading", "--max-count", "10", pattern, str(root),
            cwd=str(cwd), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=20.0)
        lines = out.decode(errors="ignore").splitlines()[:limit]
        return "\n".join(lines) or "No matches."
    regex = re.compile(pattern)
    hits: list[str] = []
    for p in sorted(root.rglob("*")):
        if len(hits) >= limit:
            break
        if not p.is_file() or any(part in _SKIP_DIRS for part in p.parts) or p.stat().st_size > 200_000:
            continue
        for idx, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1):
            if regex.search(line):
                hits.append(f"{p.relative_to(cwd.resolve()).as_posix()}:{idx}: {line[:180]}")
                if len(hits) >= limit:
                    break
    return "\n".join(hits) or "No matches."


async def _exec_shell(
    cwd: Path, command: str, timeout_s: float, mission_id: str, on_permission: ApprovalCallback
) -> str:
    dec = SafetyPolicyEngine.evaluate_acp_tool("execute", command=command, workspace_root=str(cwd))
    if not dec.allowed:
        raise PermissionError(f"Blocked by SafetyPolicyEngine: {dec.reason}")
    if dec.requires_approval:
        ok = await on_permission(
            ApprovalRequest(
                id=uuid.uuid4().hex[:12],
                mission_id=mission_id,
                action_type="native_shell_command",
                title=f"Allow shell: {command[:80]}",
                details={"command": command, "reason": dec.reason, "cwd": str(cwd)},
                risk_level=dec.risk_level,
            )
        )
        if not ok:
            raise PermissionError(f"User rejected command execution: {dec.reason}")
    shell_cmd = (
        ["powershell", "-NoProfile", "-Command", command]
        if sys.platform == "win32"
        else ["sh", "-c", command]
    )
    proc = await asyncio.create_subprocess_exec(
        *shell_cmd, cwd=str(cwd), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=max(5.0, min(timeout_s, 180.0)))
    except TimeoutError:
        proc.kill()
        return f"Command timed out after {timeout_s}s"
    txt = out.decode(errors="ignore").strip()
    return f"exit_code={proc.returncode}\n{txt}"


async def execute_workspace_tool(
    name: str,
    args: dict[str, Any],
    cwd: Path,
    mission_id: str,
    on_permission: ApprovalCallback,
    files_modified: list[str],
) -> str:
    if name == "read_file":
        target = resolve_in_worktree(cwd, str(args["path"]))
        if not target.is_file():
            return f"File not found: {args['path']}"
        if target.stat().st_size > _MAX_FILE_BYTES:
            return f"File exceeds 2 MB safety cap: {args['path']}"
        lines = target.read_text(encoding="utf-8", errors="ignore").splitlines()
        start = max(1, int(args.get("start_line", 1)))
        end = min(len(lines), int(args.get("end_line", start + 199)))
        numbered = [f"{i}: {lines[i - 1]}" for i in range(start, end + 1)]
        return f"({len(lines)} total lines)\n" + "\n".join(numbered)

    if name == "edit_file":
        target = resolve_in_worktree(cwd, str(args["path"]))
        if not target.is_file():
            return f"File not found: {args['path']}"
        old_s, new_s = str(args["target"]), str(args["replacement"])
        if not old_s:
            return "Target text cannot be empty"
        content = target.read_text(encoding="utf-8", errors="ignore")
        cnt = content.count(old_s)
        if cnt == 0:
            return f"Target text not found in {args['path']}"
        if cnt > 1 and not bool(args.get("replace_all", False)):
            return f"Target matched {cnt} times; include more context or set replace_all=true"
        updated = (
            content.replace(old_s, new_s) if args.get("replace_all") else content.replace(old_s, new_s, 1)
        )
        target.write_text(updated, encoding="utf-8")
        rel = target.relative_to(cwd.resolve()).as_posix()
        if rel not in files_modified:
            files_modified.append(rel)
        return f"Edited {rel} ({cnt} match{'es' if cnt > 1 else ''})"

    if name == "write_file":
        target = resolve_in_worktree(cwd, str(args["path"]))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(str(args.get("content", "")), encoding="utf-8")
        rel = target.relative_to(cwd.resolve()).as_posix()
        if rel not in files_modified:
            files_modified.append(rel)
        return f"Wrote {rel}"

    if name == "grep_search":
        return await _exec_grep(cwd, args)

    if name == "glob_files":
        root = resolve_in_worktree(cwd, str(args.get("subpath", "") or "."))
        pat = str(args.get("pattern", "**/*"))
        matches = [
            p.relative_to(cwd.resolve()).as_posix()
            for p in sorted(root.glob(pat))
            if p.is_file() and not any(part in _SKIP_DIRS for part in p.parts)
        ][:80]
        return "\n".join(matches) or "No files matched."

    if name == "run_command":
        return await _exec_shell(
            cwd, str(args["command"]), float(args.get("timeout_s", 90)), mission_id, on_permission
        )
    raise ValueError(f"Unknown workspace tool: {name}")
