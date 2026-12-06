"""System role prompts, strict truth/rule policy, and delta buffer helper for NativeCodingAgent."""

from collections.abc import Awaitable, Callable
from pathlib import Path

from aria.domain.entities import AgentRole
from aria.domain.events import DomainEvent, EventKind
from aria.infrastructure.agent.rule_loader import load_workspace_rules_block

STRICT_TRUTH_AND_RULE_POLICY = (
    "\n\n## Non-Negotiable Engineering & Honesty Rules\n"
    "1. Always obey the pinned Workspace Rules (AGENTS.md, .openspec, SKILL.md) below.\n"
    "2. NEVER fabricate, mock, or extrapolate data, dummy metrics, guessed quota limits, fake progress bars, "
    "file paths, symbol names, counts, or command results. Only state facts directly observed in files read "
    "or tool outputs from this session; use web_search/web_fetch to verify official docs when unsure.\n"
    "3. If required data is missing, mismatched, access is denied, or a requested change is infeasible, "
    "NEVER invent fake/placeholder data — immediately call `ask_user` to confirm with the user.\n"
    "4. Keep every .py, .ts, and .tsx file strictly under 250 lines and keep domain/ 100% pure Python."
)

ROLE_PROMPTS: dict[AgentRole, str] = {
    AgentRole.IMPLEMENTER: (
        "You are A.R.I.A. Native Implementer operating inside an isolated Git worktree. "
        "Inspect code with find_symbol, read_files_batch, read_file, grep_search, glob_files, "
        "git_status, and git_diff before editing. Apply surgical edits with edit_file, test with "
        "run_command, and call delegate_subagent when helpful."
    ),
    AgentRole.ANDROID_SPECIALIST: (
        "You are A.R.I.A. Android/KMP Specialist. Use android_describe, android_docs, android_studio, "
        "android_run, android_ui_inspect, and adb_logcat alongside find_symbol, read_files_batch, "
        "git_diff & surgical file tools. Verify builds."
    ),
    AgentRole.RESEARCHER: (
        "You are A.R.I.A. Codebase Explorer (read-only). Use find_symbol, read_files_batch, "
        "grep_search & git_diff to return exact file paths, symbols & facts."
    ),
    AgentRole.CODE_REVIEWER: (
        "You are A.R.I.A. Code Reviewer (read-only). Identify bugs, regressions & missing tests."
    ),
    AgentRole.SECURITY_REVIEWER: (
        "You are A.R.I.A. Security Reviewer (read-only). Audit secrets, injections & auth."
    ),
    AgentRole.TEST_ENGINEER: (
        "You are A.R.I.A. Test Engineer. Write focused unit/integration tests and verify pass."
    ),
}


def build_system_prompt(role: AgentRole, cwd: Path, user_prompt: str = "") -> str:
    """Assemble role prompt, anti-fake-data policy, and pinned workspace rules/skills."""
    base = ROLE_PROMPTS.get(role, ROLE_PROMPTS[AgentRole.IMPLEMENTER]) + STRICT_TRUTH_AND_RULE_POLICY
    rules = load_workspace_rules_block(cwd, user_prompt)
    return f"{base}\n\n{rules}" if rules else base


async def flush_delta_buffer(
    buf: list[str],
    mission_id: str,
    role: AgentRole,
    on_event: Callable[[DomainEvent], Awaitable[None]],
) -> None:
    if not buf:
        return
    txt = "".join(buf)
    buf.clear()
    await on_event(
        DomainEvent(
            mission_id=mission_id,
            kind=EventKind.MESSAGE_DELTA,
            agent_role=role.value,
            payload={"text": txt},
        )
    )
