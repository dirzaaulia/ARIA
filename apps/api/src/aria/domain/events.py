"""Pure domain events emitted throughout mission execution."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any


class EventKind(StrEnum):
    MISSION_CREATED = "mission_created"
    PLAN_CREATED = "plan_created"
    CONTEXT_BUILT = "context_built"
    AGENT_STARTED = "agent_started"
    THOUGHT_DELTA = "thought_delta"
    MESSAGE_DELTA = "message_delta"
    TOOL_INVOKED = "tool_invoked"
    TOOL_OBSERVED = "tool_observed"
    APPROVAL_REQUIRED = "approval_required"
    APPROVAL_RESOLVED = "approval_resolved"
    QUALITY_CHECKED = "quality_checked"
    QUALITY_RETRY = "quality_retry"
    REVIEW_COMPLETED = "review_completed"
    ARTIFACT_READY = "artifact_ready"
    WORKTREE_READY = "worktree_ready"
    MISSION_COMPLETED = "mission_completed"
    MISSION_FAILED = "mission_failed"


@dataclass(frozen=True)
class DomainEvent:
    mission_id: str
    kind: EventKind
    payload: dict[str, Any] = field(default_factory=dict)
    agent_role: str | None = None
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))
