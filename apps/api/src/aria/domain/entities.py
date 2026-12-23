"""Pure domain entities and value objects (zero external dependencies)."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any


class ExecutionMode(StrEnum):
    AUTO = "auto"
    DIRECT = "direct"
    TEAM = "team"
    MISSION = "mission"
    ORCHESTRATOR = "orchestrator"


class MissionStatus(StrEnum):
    PENDING = "pending"
    PLANNING = "planning"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AgentRole(StrEnum):
    PLANNER = "planner"
    RESEARCHER = "researcher"
    IMPLEMENTER = "implementer"
    ANDROID_SPECIALIST = "android_specialist"
    DEBUGGER = "debugger"
    TEST_ENGINEER = "test_engineer"
    CODE_REVIEWER = "code_reviewer"
    SECURITY_REVIEWER = "security_reviewer"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


@dataclass(frozen=True)
class SafetyDecision:
    allowed: bool
    requires_approval: bool
    reason: str
    risk_level: str = "low"


@dataclass(frozen=True)
class AgentCapabilities:
    agent_id: str
    display_name: str
    protocol: str
    roles: tuple[AgentRole, ...]
    supports_streaming: bool = True
    supports_permissions: bool = True
    available: bool = True
    notes: str = ""


@dataclass
class WorktreeSession:
    mission_id: str
    workspace_id: str
    repo_root: Path
    worktree_path: Path
    branch_name: str
    base_commit: str
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True)
class WorktreeChangedFile:
    path: str
    status: str


@dataclass(frozen=True)
class FileDiffPair:
    file_path: str
    original: str
    modified: str


@dataclass(frozen=True)
class ContextSlice:
    mission_id: str
    role: AgentRole
    rules_loaded: tuple[str, ...]
    repo_map_chars: int
    memory_hits: int
    attached_files: tuple[str, ...]
    total_chars: int
    budget_chars: int


@dataclass
class ApprovalRequest:
    id: str
    mission_id: str
    action_type: str
    title: str
    details: dict[str, Any]
    risk_level: str = "high"
    status: ApprovalStatus = ApprovalStatus.PENDING
    decision_note: str = ""
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True)
class AgentTaskResult:
    agent_id: str
    role: AgentRole
    content: str
    files_modified: tuple[str, ...] = ()
    success: bool = True
    error: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    model_used: str = ""
    duration_ms: int = 0


@dataclass(frozen=True)
class QualityVerdict:
    passed: bool
    checks_run: tuple[str, ...]
    summary: str
    details: str = ""


@dataclass(frozen=True)
class MemoryEntry:
    id: str
    workspace_id: str
    title: str
    content: str
    tags: tuple[str, ...]
    verified: bool
    score: float = 0.0
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True)
class HostDirEntry:
    name: str
    path: str
    is_git_repo: bool = False


@dataclass(frozen=True)
class FileTreeNode:
    path: str
    name: str
    is_dir: bool
    has_children: bool = False


@dataclass
class Conversation:
    id: str
    workspace_id: str
    title: str
    worktree_path: str | None = None
    worktree_branch: str | None = None
    acp_session_id: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True)
class ConversationMessage:
    seq: int
    conversation_id: str
    role: str
    content: str
    mission_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class Mission:
    id: str
    workspace_id: str
    objective: str
    mode: ExecutionMode
    conversation_id: str | None = None
    status: MissionStatus = MissionStatus.PENDING
    plan_steps: list[str] = field(default_factory=list)
    active_roles: list[AgentRole] = field(default_factory=list)
    worktree_path: str | None = None
    worktree_branch: str | None = None
    final_output: str = ""
    error: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
