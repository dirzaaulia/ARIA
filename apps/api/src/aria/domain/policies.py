"""Pure domain safety and execution classification policies."""

import re
from pathlib import PurePath

from aria.domain.android_policy import evaluate_android_command
from aria.domain.dlp import is_blocked_host_dir, is_sensitive_file_path
from aria.domain.entities import ExecutionMode
from aria.domain.entities import SafetyDecision as SafetyDecision

_DENY_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"rm\s+-rf\s+(/|~|\\|\$HOME|C:\\|D:\\)", "Refusing destructive root delete"),
    (r":\(\)\s*\{\s*:\|:&\s*\};:", "Refusing fork bomb"),
    (r"mkfs\.", "Refusing filesystem format"),
    (r"dd\s+if=/dev/", "Refusing raw block write"),
)

_APPROVAL_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\bgit\s+push\b", "Pushing changes to remote git repository"),
    (r"\bgit\s+reset\s+--hard\b", "Hard resetting git state"),
    (r"\bgit\s+clean\b", "Cleaning untracked files from git repository"),
    (r"\b(rm|del|erase|rmdir|Remove-Item|Clear-Content|Format-Volume)\b", "Deleting or wiping files"),
    (r"\b(pip|uv|npm|pnpm|yarn)\s+(install|add|remove|uninstall)\b", "Modifying project dependencies"),
    (r"\badb\s+(uninstall|shell\s+rm)\b", "Modifying connected Android device state"),
    (r"\b(Set-Content|Out-File|Add-Content|Invoke-Expression|iex)\b", "Executing mutating shell operation"),
    (
        r"\b(curl|wget|nc|ncat|scp|rsync|ssh|Invoke-WebRequest|Invoke-RestMethod|iwr|irm)\b",
        "Network transfer or remote shell operation",
    ),
    (
        r"(?:^|\s|/)\.env(?:\.|\b)|secret\s+config|print\s+tokens?",
        "Accessing or modifying .env / secret configuration",
    ),
)

_SAFE_READ_CMDS: frozenset[str] = frozenset(
    {
        "ls", "ll", "la", "dir", "tree", "pwd", "gl", "get-location", "get-childitem", "gci",
        "get-content", "gc", "cat", "head", "tail", "select-object", "select", "select-string",
        "sls", "where-object", "where", "?", "sort-object", "sort", "measure-object", "measure",
        "foreach-object", "foreach", "%", "format-table", "ft", "format-list", "fl", "findstr",
        "rg", "grep", "fd", "ag", "ack", "wc", "cut", "tr", "uniq", "stat", "file", "which",
        "get-command", "gcm", "echo", "write-output", "test-path", "resolve-path", "readlink",
        "realpath", "cd", "set-location", "sl", "push-location", "pushd", "type", "more",
    }
)
_SAFE_GIT_SUBCMDS: frozenset[str] = frozenset(
    {
        "status", "log", "diff", "show", "branch", "tag", "rev-parse",
        "ls-files", "remote", "describe", "grep", "blame", "shortlog",
    }
)
_UNSAFE_GIT_FLAGS: tuple[str, ...] = (
    "-d", "--delete", "-f", "--force", "-m", "set-url", "add", "rm", "remove"
)
_WRAPPER_RE = re.compile(
    r"^(?:powershell(?:\.exe)?|pwsh(?:\.exe)?|cmd(?:\.exe)?|bash|sh)\s+"
    r"(?:-[a-z]+\s+)*(?:/c|-c|-lc|-command)\s+(.+)$",
    re.IGNORECASE | re.DOTALL,
)


def _split_segments(cmd: str) -> list[str]:
    """Split shell command on unquoted ';', '&&', '||', '|', or newlines."""
    segments: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    i = 0
    n = len(cmd)
    while i < n:
        ch = cmd[i]
        if quote:
            buf.append(ch)
            if ch == quote and (i == 0 or cmd[i - 1] != "`"):
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
            i += 1
        elif ch in (";", "\n") or cmd[i : i + 2] in ("&&", "||") or ch == "|":
            seg = "".join(buf).strip()
            if seg:
                segments.append(seg)
            buf.clear()
            i += 2 if cmd[i : i + 2] in ("&&", "||") else 1
        else:
            buf.append(ch)
            i += 1
    tail = "".join(buf).strip()
    if tail:
        segments.append(tail)
    return segments


def _unwrap_shell(cmd: str) -> str:
    text = cmd.strip().strip("`")
    m = _WRAPPER_RE.match(text)
    if m:
        inner = m.group(1).strip()
        if len(inner) >= 2 and inner[0] == inner[-1] and inner[0] in ("'", '"'):
            return inner[1:-1]
        return inner
    return text


def _has_unsafe_read_arg(tokens: list[str], workspace_root: str | None) -> bool:
    for raw_tok in tokens[1:]:
        tok = raw_tok.strip("\"'`")
        if not tok or tok.startswith("-"):
            continue
        norm = tok.replace("\\", "/")
        if norm.startswith("~") or ".." in PurePath(norm).parts:
            return True
        if is_sensitive_file_path(tok) or is_blocked_host_dir(tok):
            return True
        is_abs = norm.startswith("/") or (len(norm) >= 2 and norm[1] == ":")
        if is_abs and not _is_within_workspace(tok, workspace_root):
            return True
    return False


def _is_segment_read_only(segment: str, workspace_root: str | None = None) -> bool:
    if re.search(r"(?:^|\s)>{1,2}(?:\s|$|\S)", segment):
        return False
    tokens = segment.strip().split()
    if not tokens:
        return True
    if _has_unsafe_read_arg(tokens, workspace_root):
        return False
    head = PurePath(tokens[0]).name.lower().removesuffix(".exe")
    if head == "git":
        if len(tokens) < 2:
            return True
        sub = tokens[1].lower()
        if sub not in _SAFE_GIT_SUBCMDS:
            return False
        rest_lower = {t.lower() for t in tokens[2:]}
        return not any(flag in rest_lower for flag in _UNSAFE_GIT_FLAGS)
    if head == "find":
        lowered = segment.lower()
        return not any(bad in lowered for bad in ("-delete", "-exec", "-ok", "-execdir"))
    if head in _SAFE_READ_CMDS:
        return True
    return head in {"python", "python3", "uv", "node", "npm"} and set(tokens[1:]) <= {"--version", "-V", "-v"}


def _is_within_workspace(file_path: str | None, workspace_root: str | None) -> bool:
    if not file_path or not workspace_root:
        return True
    raw = file_path.strip().replace("\\", "/")
    root = workspace_root.strip().rstrip("/\\").replace("\\", "/")
    if ".." in PurePath(raw).parts:
        return False
    if raw.startswith("/") or (len(raw) >= 2 and raw[1] == ":"):
        return raw.lower() == root.lower() or raw.lower().startswith(f"{root.lower()}/")
    return True


class SafetyPolicyEngine:
    """Evaluates commands and workspace actions without external side effects."""

    @staticmethod
    def evaluate_command(command: str) -> SafetyDecision:
        normalized = _unwrap_shell(command)
        for pattern, reason in _DENY_PATTERNS:
            if re.search(pattern, normalized, re.IGNORECASE):
                return SafetyDecision(
                    allowed=False, requires_approval=False, reason=reason, risk_level="critical"
                )
        for pattern, reason in _APPROVAL_PATTERNS:
            if re.search(pattern, normalized, re.IGNORECASE):
                return SafetyDecision(allowed=True, requires_approval=True, reason=reason, risk_level="high")
        segments = _split_segments(normalized)
        if len(segments) == 1 and (android_dec := evaluate_android_command(segments[0])) is not None:
            return android_dec
        return SafetyDecision(allowed=True, requires_approval=False, reason="Safe command", risk_level="low")

    @staticmethod
    def evaluate_acp_tool(
        kind: str | None,
        title: str | None = None,
        command: str | None = None,
        file_path: str | None = None,
        workspace_root: str | None = None,
    ) -> SafetyDecision:
        kind_l = (kind or "").strip().lower()
        if command and command.strip():
            cmd_decision = SafetyPolicyEngine.evaluate_command(command)
            if not cmd_decision.allowed or cmd_decision.requires_approval:
                return cmd_decision
            segments = _split_segments(_unwrap_shell(command))
            if segments and all(
                _is_segment_read_only(seg, workspace_root)
                or ((ad := evaluate_android_command(seg)) is not None and not ad.requires_approval)
                for seg in segments
            ):
                return SafetyDecision(True, False, "Auto-approved read-only / dev-loop command", "low")
            return SafetyDecision(True, True, "Shell command requires human confirmation", "medium")

        if kind_l in {"read", "search", "think", "fetch"}:
            return SafetyDecision(True, False, f"Auto-approved {kind_l} inspection", "low")
        if kind_l == "delete":
            return SafetyDecision(True, True, "File deletion requires human approval", "high")
        if kind_l in {"edit", "write", "move"}:
            if not _is_within_workspace(file_path, workspace_root):
                return SafetyDecision(True, True, f"Edit outside workspace root ({file_path})", "high")
            return SafetyDecision(True, False, "Auto-approved workspace edit", "low")

        candidate = (title or "").strip().strip("`")
        if candidate.lower().startswith("run "):
            candidate = candidate[4:].strip().strip("`")
        if candidate and candidate.lower() != "acp tool permission":
            return SafetyPolicyEngine.evaluate_acp_tool(
                "execute", command=candidate, file_path=file_path, workspace_root=workspace_root
            )
        return SafetyDecision(True, True, "Unclassified ACP tool requires approval", "medium")

    @staticmethod
    def classify_execution_mode(objective: str, requested: ExecutionMode) -> ExecutionMode:
        if requested != ExecutionMode.AUTO:
            return requested
        lowered = objective.lower()
        mission_keywords = (
            "refactor", "migrate", "architect", "end-to-end", "multi-screen", "build feature"
        )
        team_keywords = (
            "fix", "implement", "add ", "update", "create ", "test", "review", "compose", "gradle"
        )
        if len(objective) > 220 or any(k in lowered for k in mission_keywords):
            return ExecutionMode.MISSION
        if any(k in lowered for k in team_keywords):
            return ExecutionMode.TEAM
        return ExecutionMode.DIRECT
