"""Use Case service managing Workspace -> Multi-Turn Conversations & reused Git Worktrees."""

import uuid
from pathlib import Path
from typing import Any

from aria.application.services.compaction import ConversationCompactor
from aria.application.services.mission_service import MissionService
from aria.domain.agent_tools import EnginePreference
from aria.domain.entities import (
    Conversation,
    ExecutionMode,
    Mission,
    MissionStatus,
    WorktreeSession,
)
from aria.domain.ports import ConversationRepoPort, WorkspacePort


class ConversationService:
    """Orchestrates Claude Code / Antigravity style multi-turn threads per Workspace Folder."""

    def __init__(
        self,
        convs: ConversationRepoPort,
        missions: MissionService,
        workspaces: WorkspacePort,
        compactor: ConversationCompactor | None = None,
    ) -> None:
        self._convs = convs
        self._missions = missions
        self._workspaces = workspaces
        self._compactor = compactor

    async def create_conversation(
        self, workspace_id: str, workspace_path: Path, title: str = "New Thread"
    ) -> Conversation:
        conv_id = f"conv-{uuid.uuid4().hex[:10]}"
        wt = self._workspaces.ensure_worktree(conv_id, workspace_id, workspace_path)
        conv = Conversation(
            id=conv_id,
            workspace_id=workspace_id,
            title=title.strip() or "New Thread",
            worktree_path=str(wt.worktree_path),
            worktree_branch=wt.branch_name,
        )
        return await self._convs.create_conversation(conv)

    async def send_turn(
        self,
        conv: Conversation,
        workspace_path: Path,
        prompt: str,
        requested_mode: ExecutionMode,
        engine: EnginePreference = EnginePreference.AUTO,
    ) -> Mission:
        wt = self._workspaces.ensure_worktree(conv.id, conv.workspace_id, workspace_path)
        conv.worktree_path = str(wt.worktree_path)
        conv.worktree_branch = wt.branch_name

        # Auto-title thread from first user prompt if still generic
        if conv.title in ("New Thread", "New Conversation", "Untitled"):
            conv.title = prompt.strip().splitlines()[0][:55]
        await self._convs.update_conversation(conv)

        prior = await self._convs.list_messages(conv.id, limit=24)
        history_text = (
            await self._compactor.build_history(prior)
            if self._compactor is not None
            else "\n".join(f"[{m.role.upper()}]: {m.content[:500]}" for m in prior[-8:] if m.content.strip())
        )
        await self._convs.append_message(conv.id, role="user", content=prompt)

        async def _on_done(mission: Mission, out: dict[str, Any]) -> None:
            if mission.status == MissionStatus.FAILED:
                reply = f"Execution error: {mission.error or 'unknown'}"
            elif mission.status == MissionStatus.CANCELLED:
                reply = mission.final_output or "Execution cancelled or rejected."
            else:
                reply = mission.final_output or "Task completed."
            meta = {
                "status": mission.status.value,
                "mode": mission.mode.value,
                "engine_used": out.get("engine_used", ""),
                "model_used": out.get("model_used", ""),
                "duration_ms": out.get("duration_ms", 0),
                "quality_passed": out.get("quality_passed", True),
                "quality_summary": out.get("quality_summary", ""),
                "files_modified": out.get("files_modified", []),
            }
            await self._convs.append_message(
                conv.id, role="assistant", content=reply, mission_id=mission.id, metadata=meta
            )

        return await self._missions.dispatch_mission(
            workspace_id=conv.workspace_id,
            workspace_path=workspace_path,
            objective=prompt,
            requested_mode=requested_mode,
            conversation_id=conv.id,
            worktree_session=wt,
            conversation_history=history_text,
            on_complete=_on_done,
            engine=engine.value,
        )

    async def compact_conversation(self, conv: Conversation) -> dict[str, Any]:
        msgs = await self._convs.list_messages(conv.id, limit=60)
        compactor = self._compactor or ConversationCompactor()
        summary = await compactor.compact_messages(msgs)
        saved = await self._convs.append_message(
            conv.id,
            role="assistant",
            content=f"**Conversation Context Compacted**\n\n{summary}",
            metadata={"compacted": True, "source_messages": len(msgs)},
        )
        return {"compacted": True, "source_messages": len(msgs), "seq": saved.seq, "summary": summary}

    def get_worktree_session(self, conv: Conversation, repo_root: Path) -> WorktreeSession:
        return WorktreeSession(
            mission_id=conv.id,
            workspace_id=conv.workspace_id,
            repo_root=repo_root,
            worktree_path=Path(conv.worktree_path or repo_root),
            branch_name=conv.worktree_branch or "HEAD",
            base_commit="HEAD",
        )

    async def delete_conversation(self, conv: Conversation, repo_root: Path) -> bool:
        if conv.worktree_branch and conv.worktree_branch.startswith("aria/"):
            self._workspaces.discard_worktree(self.get_worktree_session(conv, repo_root))
        return await self._convs.delete_conversation(conv.id)
