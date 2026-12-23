"""Typed LangGraph state schema for A.R.I.A. mission workflows."""

from typing import NotRequired, TypedDict


class MissionGraphState(TypedDict):
    mission_id: str
    workspace_id: str
    worktree_path: str
    objective: str
    mode: str
    engine: NotRequired[str]
    engine_used: NotRequired[str]
    model_used: NotRequired[str]
    duration_ms: NotRequired[int]
    conversation_history: str
    plan_steps: list[str]
    context_text: str
    agent_output: str
    files_modified: list[str]
    quality_passed: bool
    quality_summary: str
    approved: bool
    retry_count: int
    max_retries: int
    verify_feedback: str
    review_notes: str
    execution_applied: bool
    swarm_brief: NotRequired[str]
    review_retries: NotRequired[int]
    review_needs_fix: NotRequired[bool]
