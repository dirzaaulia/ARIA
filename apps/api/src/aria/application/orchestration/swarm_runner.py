"""Application-layer Parallel Multi-Role Swarm Recon & Diff-Aware Auto-Fix Reviewer."""

import asyncio
import difflib
import logging
import re
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from aria.application.orchestration.graph_state import MissionGraphState
from aria.domain.dlp import is_sensitive_file_path, redact_secrets
from aria.domain.entities import AgentRole, ExecutionMode
from aria.domain.events import EventKind
from aria.domain.ports import LLMRouterPort, WorkspacePort

logger = logging.getLogger("aria.swarm")

_NEEDS_FIX_RE = re.compile(r"REVIEW_STATUS\s*:\s*NEEDS_FIX\b", re.IGNORECASE)
EmitFn = Callable[[str, EventKind, dict[str, Any], str | None], Awaitable[None]]


def collect_worktree_diff(workspace: WorkspacePort | None, worktree_path: Path, max_chars: int = 7000) -> str:
    """Gather DLP-redacted unified diffs across modified worktree files."""
    if workspace is None or not worktree_path.exists():
        return ""
    try:
        changed = workspace.list_changed_files(worktree_path)
    except Exception:
        return ""
    chunks: list[str] = []
    used = 0
    for item in changed[:12]:
        if is_sensitive_file_path(item.path):
            continue
        try:
            pair = workspace.get_diff_pair(worktree_path, item.path)
        except Exception:
            logger.debug("diff context skipped for %s", item.path, exc_info=True)
            continue
        diff_lines = list(
            difflib.unified_diff(
                pair.original.splitlines()[:350],
                pair.modified.splitlines()[:350],
                fromfile=f"a/{item.path}",
                tofile=f"b/{item.path}",
                lineterm="",
                n=2,
            )
        )
        block = "\n".join(diff_lines) if diff_lines else f"--- {item.path} ({item.status})"
        chunks.append(block)
        used += len(block)
        if used >= max_chars:
            break
    return redact_secrets("\n\n".join(chunks))[:max_chars]


def parse_review_verdict(text: str) -> tuple[bool, str]:
    """Return (needs_fix, feedback) only when REVIEW_STATUS: NEEDS_FIX is explicitly emitted."""
    if _NEEDS_FIX_RE.search(text or ""):
        return True, (text or "").strip()[:1800]
    return False, ""


async def _safe_complete(llm: LLMRouterPort, system: str, prompt: str, role: AgentRole) -> str:
    res = await llm.complete(system=system, prompt=prompt, role=role)
    return str(res.get("content", "")).strip()


async def run_parallel_recon(llm: LLMRouterPort, state: MissionGraphState, emit: EmitFn) -> str:
    """Run Researcher and Security Reviewer in parallel before coding in TEAM/MISSION modes."""
    obj = state["objective"]
    ctx = state.get("context_text", "")
    tasks = (
        _safe_complete(
            llm,
            "You are A.R.I.A. Swarm Researcher. Map exact files, symbols & edge cases concisely.",
            f"Objective: {obj}\n\nContext:\n{ctx[:6000]}",
            AgentRole.RESEARCHER,
        ),
        _safe_complete(
            llm,
            "You are A.R.I.A. Swarm Security Reviewer. List concise security/privacy guardrails.",
            f"Objective: {obj}\n\nContext:\n{ctx[:4000]}",
            AgentRole.SECURITY_REVIEWER,
        ),
    )
    results = await asyncio.gather(*tasks, return_exceptions=True)
    sections: list[str] = []
    for role, out in zip((AgentRole.RESEARCHER, AgentRole.SECURITY_REVIEWER), results, strict=True):
        if isinstance(out, BaseException) or not out:
            continue
        cleaned = redact_secrets(out)
        sections.append(f"[{role.value}]\n{cleaned[:1150]}")
        await emit(
            state["mission_id"],
            EventKind.THOUGHT_DELTA,
            {"text": f"[Swarm Recon · {role.value}]\n{cleaned[:400]}\n"},
            role.value,
        )
    return "\n\n".join(sections)[:2400]


async def prepare_execution_prompt_and_recon(
    llm: LLMRouterPort,
    state: MissionGraphState,
    emit: EmitFn,
    build_prompt: Callable[[MissionGraphState], str],
) -> tuple[str, str]:
    """Run parallel recon on initial TEAM/MISSION pass and return (prompt, swarm_brief)."""
    brief = state.get("swarm_brief", "")
    is_first_swarm = (
        state["mode"] in (ExecutionMode.MISSION.value, ExecutionMode.TEAM.value)
        and not brief
        and state.get("retry_count", 0) == 0
        and state.get("review_retries", 0) == 0
    )
    if is_first_swarm:
        brief = await run_parallel_recon(llm, state, emit)
    exec_state: MissionGraphState = {**state, "swarm_brief": brief}
    return build_prompt(exec_state), brief


async def run_diff_aware_review(
    llm: LLMRouterPort, workspace: WorkspacePort | None, state: MissionGraphState
) -> tuple[str, bool, str]:
    """Run Code Reviewer (+ Security Reviewer in parallel when applicable) on real git diffs."""
    diff_text = collect_worktree_diff(workspace, Path(state["worktree_path"]))
    modified = ", ".join(state.get("files_modified", [])) or "none"
    diff_section = f"\n\nActual Unified Diff:\n{diff_text}" if diff_text else ""
    rev_prompt = (
        f"Objective: {state['objective']}\n"
        f"Files Modified: {modified}\n"
        f"Quality Passed: {state.get('quality_passed', True)}\n"
        f"Quality Summary: {state.get('quality_summary', '')}"
        f"{diff_section}\n\n"
        f"Agent Output:\n{state.get('agent_output', '')[:2500]}"
    )
    code_sys = (
        "You are A.R.I.A. Diff-Aware Code Reviewer. Start with `REVIEW_STATUS: PASS` or "
        "`REVIEW_STATUS: NEEDS_FIX` (only for real bugs, broken logic, or security issues)."
    )
    run_sec = bool(diff_text) or state["mode"] == ExecutionMode.MISSION.value
    coros: list[Awaitable[str]] = [_safe_complete(llm, code_sys, rev_prompt, AgentRole.CODE_REVIEWER)]
    if run_sec:
        sec_sys = (
            "You are A.R.I.A. Diff-Aware Security Reviewer. Inspect diff for secrets, injections, "
            "auth flaws; start with `REVIEW_STATUS: PASS` or `REVIEW_STATUS: NEEDS_FIX`."
        )
        coros.append(_safe_complete(llm, sec_sys, rev_prompt, AgentRole.SECURITY_REVIEWER))

    raw_results = await asyncio.gather(*coros, return_exceptions=True)
    code_raw = raw_results[0]
    code_notes = f"Reviewer skipped: {code_raw}" if isinstance(code_raw, BaseException) else code_raw
    sec_raw = raw_results[1] if len(raw_results) > 1 else ""
    sec_notes = "" if isinstance(sec_raw, BaseException) else str(sec_raw).strip()

    if not sec_notes or sec_notes == code_notes or sec_notes.startswith("Reviewer skipped"):
        combined = code_notes
    else:
        combined = f"{code_notes}\n\n### Security Review\n{sec_notes}"

    code_fix, code_fb = parse_review_verdict(code_notes)
    sec_fix, sec_fb = parse_review_verdict(sec_notes)
    needs_fix = code_fix or sec_fix
    fix_feedback = "\n\n".join(x for x in (code_fb, sec_fb) if x)[:1800]
    return combined, needs_fix, fix_feedback


async def execute_review_step(
    llm: LLMRouterPort,
    workspace: WorkspacePort | None,
    state: MissionGraphState,
    emit: EmitFn,
) -> dict[str, Any]:
    """Run diff-aware review and trigger 1 auto-fix execute loop if NEEDS_FIX."""
    notes, needs_fix, fix_feedback = await run_diff_aware_review(llm, workspace, state)
    await emit(
        state["mission_id"],
        EventKind.REVIEW_COMPLETED,
        {"notes": notes[:500], "needs_fix": needs_fix},
        AgentRole.CODE_REVIEWER.value,
    )
    can_autofix = (
        needs_fix
        and state.get("review_retries", 0) < 1
        and state.get("quality_passed", True)
        and state.get("execution_applied", False)
    )
    if can_autofix:
        await emit(
            state["mission_id"],
            EventKind.QUALITY_RETRY,
            {
                "attempt": 1,
                "max_retries": 1,
                "reason": "review_needs_fix",
                "summary": fix_feedback[:400],
            },
            AgentRole.CODE_REVIEWER.value,
        )
        return {
            "review_notes": notes,
            "review_needs_fix": True,
            "review_retries": state.get("review_retries", 0) + 1,
            "verify_feedback": f"Code/Security Review requested fixes:\n{fix_feedback}",
        }
    return {"review_notes": notes, "review_needs_fix": False}
