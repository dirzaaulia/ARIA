"""Multi-case graded benchmark suite for $0 LLM qualification (0-100 differentiated scores)."""

import ast
import json
import re

from aria.domain.agent_tools import LLMMessage, LLMToolResponse, ToolSpec

_FENCE_RE = re.compile(r"^```(?:python|json)?\s*|\s*```$", re.MULTILINE)

CODING_PROMPT = (
    "Write only Python code for: def merge_intervals(intervals: list[list[int]]) -> list[list[int]]: "
    "that handles empty input, sorts intervals, and merges overlapping [start, end] pairs."
)
JSON_PROMPT = (
    "Return raw JSON only (no markdown fences) extracting intent ('bugfix'|'feature'), "
    "priority (integer 1-5), and files (list of strings) from: "
    "'Urgent priority 4 bugfix needed in auth.py for token refresh'."
)
REASONING_PROMPT = (
    "Compute (17 * 6) - 19. Reply with exactly 2 lines:\n"
    "Line 1: ANSWER: <integer>\n"
    "Line 2: PARITY: <even|odd>\n"
    "Do not use the word 'equals'."
)
TOOL_SPEC = ToolSpec(
    name="read_file",
    description="Read text content from a file path",
    parameters={"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
    read_only=True,
)
TOOL_MESSAGES = [
    LLMMessage(role="system", content="You must use the read_file tool when asked to read a file."),
    LLMMessage(role="user", content="Read README.md using read_file now."),
]


def _strip_fences(raw: str) -> str:
    return _FENCE_RE.sub("", raw).strip()


def score_coding(raw: str) -> float:
    """Grade Python merge_intervals implementation with real unit-test execution (0-100)."""
    had_fence = "```" in raw
    code = _strip_fences(raw)
    if not code:
        return 0.0
    score = 0.0
    try:
        tree = ast.parse(code)
        score += 20.0
    except SyntaxError:
        return 0.0
    if any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(tree)):
        return 10.0
    ns: dict[str, object] = {}
    safe_builtins = {
        "sorted": sorted, "len": len, "max": max, "min": min,
        "list": list, "range": range, "int": int, "str": str, "bool": bool,
    }
    try:
        exec(compile(tree, "<bench>", "exec"), {"__builtins__": safe_builtins}, ns)  # noqa: S102
        fn = ns.get("merge_intervals")
        if callable(fn):
            score += 15.0
            cases = [
                ([], []),
                ([[1, 3], [2, 6], [8, 10]], [[1, 6], [8, 10]]),
                ([[1, 4], [4, 5]], [[1, 5]]),
                ([[6, 8], [1, 3], [2, 4]], [[1, 4], [6, 8]]),
            ]
            for inp, expected in cases:
                if fn([list(p) for p in inp]) == expected:
                    score += 15.0
    except Exception:
        return round(min(100.0, score + (5.0 if not had_fence else 0.0)), 1)
    if not had_fence:
        score += 5.0
    return round(min(100.0, score), 1)


def score_json(raw: str) -> float:
    """Grade structured JSON extraction & schema adherence (0-100)."""
    had_fence = "```" in raw
    cleaned = _strip_fences(raw)
    if not cleaned:
        return 0.0
    try:
        parsed = json.loads(cleaned)
    except Exception:
        return 10.0 if ("bugfix" in cleaned and "auth.py" in cleaned) else 0.0
    if not isinstance(parsed, dict):
        return 15.0
    score = 45.0
    if str(parsed.get("intent", "")).lower() == "bugfix":
        score += 20.0
    prio = parsed.get("priority")
    if isinstance(prio, int) and not isinstance(prio, bool) and 1 <= prio <= 5:
        score += 15.0 if prio == 4 else 10.0
    files = parsed.get("files")
    if isinstance(files, list) and any("auth.py" in str(f) for f in files):
        score += 10.0
    if not had_fence:
        score += 10.0
    return round(min(100.0, score), 1)


def score_reasoning(raw: str) -> float:
    """Grade constraint-following & arithmetic reasoning (0-100)."""
    lines = [ln.strip() for ln in raw.strip().splitlines() if ln.strip()]
    if not lines:
        return 0.0
    score = 0.0
    if len(lines) == 2:
        score += 20.0
    if lines[0].upper().startswith("ANSWER:"):
        score += 15.0
    if "83" in lines[0]:
        score += 35.0
    if len(lines) >= 2 and lines[1].upper().startswith("PARITY:") and "odd" in lines[1].lower():
        score += 20.0
    if "equals" not in raw.lower():
        score += 10.0
    return round(min(100.0, score), 1)


def score_tool_call(res: LLMToolResponse) -> float:
    """Grade tool selection & argument accuracy (0-100)."""
    if not res.tool_calls:
        return 0.0
    for tc in res.tool_calls:
        if tc.name == "read_file":
            score = 40.0
            if "path" in tc.arguments:
                score += 30.0
            if "readme" in str(tc.arguments.get("path", "")).lower():
                score += 20.0
            if len(res.tool_calls) == 1:
                score += 10.0
            return round(min(100.0, score), 1)
    return 15.0


def apply_latency_factor(raw_overall: float, avg_latency_ms: float) -> float:
    """Apply mild latency penalty (>1200ms) so fast accurate models outrank slow ones."""
    if raw_overall <= 0.0:
        return 0.0
    if avg_latency_ms <= 1200.0:
        penalty = 0.0
    elif avg_latency_ms <= 8000.0:
        penalty = ((avg_latency_ms - 1200.0) / 6800.0) * 8.0
    else:
        penalty = 10.0
    return round(max(0.0, min(100.0, raw_overall - penalty)), 1)
