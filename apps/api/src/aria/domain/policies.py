"""Pure domain safety and execution classification policies."""

import re
from dataclasses import dataclass

from aria.domain.entities import ExecutionMode


@dataclass(frozen=True)
class SafetyDecision:
    allowed: bool
    requires_approval: bool
    reason: str
    risk_level: str = "low"


_DENY_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"rm\s+-rf\s+(/|~|\\|\$HOME|C:\\|D:\\)", "Refusing destructive root delete"),
    (r":\(\)\s*\{\s*:\|:&\s*\};:", "Refusing fork bomb"),
    (r"mkfs\.", "Refusing filesystem format"),
    (r"dd\s+if=/dev/", "Refusing raw block write"),
)

_APPROVAL_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\bgit\s+push\b", "Pushing changes to remote git repository"),
    (r"\bgit\s+reset\s+--hard\b", "Hard resetting git state"),
    (r"\b(rm|del|rmdir|Remove-Item)\b", "Deleting files or directories"),
    (r"\b(pip|uv|npm|pnpm)\s+(install|add|remove|uninstall)\b", "Modifying project dependencies"),
    (r"\badb\s+(uninstall|shell\s+rm)\b", "Modifying connected Android device state"),
)


class SafetyPolicyEngine:
    """Evaluates commands and workspace actions without external side effects."""

    @staticmethod
    def evaluate_command(command: str) -> SafetyDecision:
        normalized = command.strip()
        for pattern, reason in _DENY_PATTERNS:
            if re.search(pattern, normalized, re.IGNORECASE):
                return SafetyDecision(
                    allowed=False, requires_approval=False, reason=reason, risk_level="critical"
                )
        for pattern, reason in _APPROVAL_PATTERNS:
            if re.search(pattern, normalized, re.IGNORECASE):
                return SafetyDecision(allowed=True, requires_approval=True, reason=reason, risk_level="high")
        return SafetyDecision(allowed=True, requires_approval=False, reason="Safe command", risk_level="low")

    @staticmethod
    def classify_execution_mode(objective: str, requested: ExecutionMode) -> ExecutionMode:
        if requested != ExecutionMode.AUTO:
            return requested
        lowered = objective.lower()
        mission_keywords = ("refactor", "migrate", "architect", "end-to-end", "multi-screen", "build feature")
        team_keywords = (
            "fix",
            "implement",
            "add ",
            "update",
            "create ",
            "test",
            "review",
            "compose",
            "gradle",
        )
        if len(objective) > 220 or any(k in lowered for k in mission_keywords):
            return ExecutionMode.MISSION
        if any(k in lowered for k in team_keywords):
            return ExecutionMode.TEAM
        return ExecutionMode.DIRECT
