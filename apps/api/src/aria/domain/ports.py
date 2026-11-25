"""Domain port interfaces (dependency inversion boundary)."""

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Protocol

from aria.domain.entities import (
    AgentCapabilities,
    AgentRole,
    AgentTaskResult,
    ApprovalRequest,
    ApprovalStatus,
    FileDiffPair,
    MemoryEntry,
    Mission,
    QualityVerdict,
    WorktreeChangedFile,
    WorktreeSession,
)
from aria.domain.events import DomainEvent


class AgentGatewayPort(Protocol):
    async def discover(self) -> AgentCapabilities: ...
    async def start_session(self, cwd: Path, role: AgentRole) -> str: ...
    async def run_task(
        self,
        session_id: str,
        prompt: str,
        role: AgentRole,
        on_event: Callable[[DomainEvent], Awaitable[None]],
        on_permission: Callable[[ApprovalRequest], Awaitable[bool]],
        mission_id: str,
    ) -> AgentTaskResult: ...
    async def cancel(self, session_id: str) -> None: ...
    async def close_session(self, session_id: str) -> None: ...


class LLMRouterPort(Protocol):
    async def complete(self, system: str, prompt: str, role: AgentRole) -> dict[str, Any]: ...
    def provider_status(self) -> list[dict[str, Any]]: ...


class WorkspacePort(Protocol):
    def create_worktree(self, mission_id: str, workspace_id: str, repo_root: Path) -> WorktreeSession: ...
    def list_changed_files(self, worktree_path: Path) -> list[WorktreeChangedFile]: ...
    def get_diff_pair(self, worktree_path: Path, file_path: str) -> FileDiffPair: ...
    def merge_worktree(self, session: WorktreeSession, commit_message: str) -> dict[str, Any]: ...
    def discard_worktree(self, session: WorktreeSession) -> None: ...


class MemoryStorePort(Protocol):
    async def save_finding(
        self, workspace_id: str, title: str, content: str, tags: tuple[str, ...]
    ) -> MemoryEntry: ...
    async def hybrid_search(self, workspace_id: str, query: str, limit: int = 5) -> list[MemoryEntry]: ...


class MissionRepoPort(Protocol):
    async def create_mission(self, mission: Mission) -> Mission: ...
    async def update_mission(self, mission: Mission) -> None: ...
    async def get_mission(self, mission_id: str) -> Mission | None: ...
    async def list_missions(self, limit: int = 30) -> list[Mission]: ...
    async def append_event(self, event: DomainEvent) -> None: ...
    async def list_events(self, mission_id: str) -> list[DomainEvent]: ...


class ApprovalPort(Protocol):
    async def get_approval(self, approval_id: str) -> ApprovalRequest | None: ...
    async def create_approval(self, req: ApprovalRequest) -> ApprovalRequest: ...
    async def resolve_approval(
        self, approval_id: str, status: ApprovalStatus, note: str = ""
    ) -> ApprovalRequest | None: ...
    async def list_pending(self, mission_id: str | None = None) -> list[ApprovalRequest]: ...


class VerifierPort(Protocol):
    async def verify_workspace(self, worktree_path: Path, stack_hint: str = "") -> QualityVerdict: ...


class EventBusPort(Protocol):
    async def publish(self, event: DomainEvent) -> None: ...


class TelemetryPort(Protocol):
    async def record_span(
        self,
        mission_id: str,
        name: str,
        attributes: dict[str, Any],
        duration_ms: float,
        status: str = "ok",
    ) -> None: ...
    async def list_spans(self, mission_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]: ...
