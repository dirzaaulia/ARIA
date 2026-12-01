"""Tool schemas for the isolated Native $0 coding worktree toolbelt."""

from aria.domain.agent_tools import ToolSpec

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
