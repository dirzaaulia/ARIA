"""Pydantic response models; they define the OpenAPI contract the web client is generated from."""

from typing import Any

from pydantic import BaseModel


class WorkspaceOut(BaseModel):
    id: str
    name: str
    path: str
    default_branch: str
    stack: str
    exists: bool | None = None


class ConversationOut(BaseModel):
    id: str
    workspace_id: str
    title: str
    worktree_path: str | None
    worktree_branch: str | None
    created_at: str
    updated_at: str


class ConversationMessageOut(BaseModel):
    seq: int
    conversation_id: str
    mission_id: str | None
    role: str
    content: str
    metadata: dict[str, Any]
    created_at: str


class TurnOut(BaseModel):
    mission_id: str
    conversation_id: str
    conversation_title: str
    mode: str
    engine: str
    worktree_path: str | None
    worktree_branch: str | None


class MissionOut(BaseModel):
    id: str
    workspace_id: str
    conversation_id: str | None
    objective: str
    mode: str
    status: str
    plan_steps: list[str]
    active_roles: list[str]
    worktree_path: str | None
    worktree_branch: str | None
    final_output: str
    error: str | None
    created_at: str
    updated_at: str


class DispatchOut(BaseModel):
    id: str
    status: str
    mode: str
    worktree_path: str | None
    worktree_branch: str | None


class MissionEventOut(BaseModel):
    mission_id: str
    kind: str
    agent_role: str | None
    payload: dict[str, Any]
    timestamp: str


class ChangedFileOut(BaseModel):
    path: str
    status: str


class DiffPairOut(BaseModel):
    file_path: str
    original: str
    modified: str


class DiffOut(BaseModel):
    files: list[ChangedFileOut]
    active_diff: DiffPairOut | None


class FileTreeNodeOut(BaseModel):
    path: str
    name: str
    is_dir: bool
    has_children: bool | None = None


class MemoryHitOut(BaseModel):
    id: str
    title: str
    content: str
    tags: list[str]
    score: float
