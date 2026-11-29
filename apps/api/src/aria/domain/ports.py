"""Domain port interfaces (dependency inversion boundary)."""

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Protocol

from aria.domain.acp_profiles import ACPProfile, ACPProfileStatus
from aria.domain.agent_tools import LLMMessage, LLMToolResponse, ToolSpec
from aria.domain.entities import (
    AgentCapabilities,
    AgentRole,
    AgentTaskResult,
    ApprovalRequest,
    ApprovalStatus,
    Conversation,
    ConversationMessage,
    FileDiffPair,
    MemoryEntry,
    Mission,
    QualityVerdict,
    WorktreeChangedFile,
    WorktreeSession,
)
from aria.domain.events import DomainEvent
from aria.domain.model_registry import ModelLifecycle, RegisteredModel

ApprovalCallback = Callable[[ApprovalRequest], Awaitable[bool]]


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


class ToolLLMRouterPort(Protocol):
    async def complete(self, system: str, prompt: str, role: AgentRole) -> dict[str, Any]: ...
    async def complete_with_tools(
        self,
        messages: list[LLMMessage],
        tools: list[ToolSpec],
        role: AgentRole,
        on_delta: Callable[[str], Awaitable[None]] | None = None,
    ) -> LLMToolResponse: ...
    def provider_status(self) -> list[dict[str, Any]]: ...


class WorkspacePort(Protocol):
    def create_worktree(self, mission_id: str, workspace_id: str, repo_root: Path) -> WorktreeSession: ...
    def ensure_worktree(self, key_id: str, workspace_id: str, repo_root: Path) -> WorktreeSession: ...
    def list_changed_files(self, worktree_path: Path) -> list[WorktreeChangedFile]: ...
    def get_diff_pair(self, worktree_path: Path, file_path: str) -> FileDiffPair: ...
    def merge_worktree(self, session: WorktreeSession, commit_message: str) -> dict[str, Any]: ...
    def discard_worktree(self, session: WorktreeSession) -> None: ...


class ConversationRepoPort(Protocol):
    async def create_conversation(self, conv: Conversation) -> Conversation: ...
    async def get_conversation(self, conversation_id: str) -> Conversation | None: ...
    async def list_by_workspace(self, workspace_id: str) -> list[Conversation]: ...
    async def update_conversation(self, conv: Conversation) -> None: ...
    async def delete_conversation(self, conversation_id: str) -> bool: ...
    async def append_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        mission_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ConversationMessage: ...
    async def list_messages(self, conversation_id: str, limit: int = 100) -> list[ConversationMessage]: ...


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


class MCPPort(Protocol):
    async def list_servers(self) -> list[dict[str, Any]]: ...
    async def list_server_tools(self, server_name: str) -> list[dict[str, Any]]: ...
    async def call_server_tool(
        self, server_name: str, tool_name: str, arguments: dict[str, Any]
    ) -> Any: ...


class ModelRegistryPort(Protocol):
    async def upsert_many(self, models: list[RegisteredModel]) -> int: ...
    async def list_models(
        self, status: ModelLifecycle | None = None, gateway: str | None = None
    ) -> list[RegisteredModel]: ...
    async def get_model(self, registry_id: str) -> RegisteredModel | None: ...
    async def update_health(
        self,
        registry_id: str,
        *,
        success: bool,
        latency_ms: float,
        status: ModelLifecycle | None = None,
        cooldown_seconds: float = 0.0,
    ) -> None: ...
    async def update_qualification(
        self,
        registry_id: str,
        *,
        status: ModelLifecycle,
        benchmark_score: float,
        category_scores: dict[str, float],
        avg_latency_ms: float,
    ) -> None: ...


class ACPProfileRepoPort(Protocol):
    async def list_profiles(self) -> list[ACPProfile]: ...
    async def get_profile(self, profile_id: str) -> ACPProfile | None: ...
    async def upsert_profile(self, profile: ACPProfile) -> ACPProfile: ...
    async def delete_profile(self, profile_id: str) -> bool: ...
    async def record_usage(self, profile_id: str) -> None: ...
    async def record_failure(
        self,
        profile_id: str,
        status: ACPProfileStatus,
        cooldown_seconds: float,
        error: str,
    ) -> None: ...
    async def reset_health(self, profile_id: str) -> ACPProfile | None: ...
