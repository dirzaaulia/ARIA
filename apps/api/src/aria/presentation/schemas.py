"""Pydantic request and response DTOs for FastAPI routers."""

from typing import Literal

from pydantic import BaseModel, Field


class DispatchMissionRequest(BaseModel):
    workspace_id: str = Field(..., min_length=1)
    objective: str = Field(..., min_length=3)
    mode: Literal["auto", "direct", "team", "mission"] = "auto"


class RegisterWorkspaceRequest(BaseModel):
    id: str | None = None
    name: str = Field(..., min_length=1)
    path: str = Field(..., min_length=1)
    default_branch: str = "main"


class ApprovalDecisionRequest(BaseModel):
    approved: bool
    note: str = ""


class MergeWorktreeRequest(BaseModel):
    commit_message: str = Field(..., min_length=3)


class SaveMemoryRequest(BaseModel):
    workspace_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=2)
    content: str = Field(..., min_length=3)
    tags: list[str] = Field(default_factory=list)
