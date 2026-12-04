"""Pydantic request and response DTOs for FastAPI routers."""

from typing import Literal

from pydantic import BaseModel, Field


class DispatchMissionRequest(BaseModel):
    workspace_id: str = Field(..., min_length=1)
    objective: str = Field(..., min_length=3)
    mode: Literal["auto", "direct", "team", "mission"] = "auto"
    engine: Literal["auto", "acp", "native"] = "auto"


class RegisterWorkspaceRequest(BaseModel):
    id: str | None = None
    name: str = Field(..., min_length=1)
    path: str = Field(..., min_length=1)
    default_branch: str = "main"


class CloneWorkspaceRequest(BaseModel):
    repo_url: str = Field(..., min_length=6)
    target_parent: str = Field(..., min_length=1)
    folder_name: str = ""
    username: str = ""
    token: str = ""


class FileWriteRequest(BaseModel):
    file_path: str = Field(..., min_length=1)
    content: str = ""


class FileCreateRequest(BaseModel):
    path: str = Field(..., min_length=1)
    is_dir: bool = False


class FileRenameRequest(BaseModel):
    old_path: str = Field(..., min_length=1)
    new_path: str = Field(..., min_length=1)


class VoiceSynthesizeRequest(BaseModel):
    text: str = Field(..., min_length=1)
    voice: str = "en-US-AvaMultilingualNeural"
    rate: str = "+0%"


class CreateConversationRequest(BaseModel):
    title: str = "New Thread"


class RenameConversationRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)


class SendTurnRequest(BaseModel):
    prompt: str = Field(..., min_length=1)
    mode: Literal["auto", "direct", "team", "mission"] = "auto"
    engine: Literal["auto", "acp", "native"] = "auto"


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


class QualifyModelRequest(BaseModel):
    registry_id: str = Field(..., min_length=1)


class ToggleModelRequest(BaseModel):
    registry_id: str = Field(..., min_length=1)
    enabled: bool
