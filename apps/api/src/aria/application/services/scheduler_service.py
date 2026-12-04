"""Background cron scheduler service triggering MissionService on due schedules."""

import asyncio
import contextlib
import logging
from pathlib import Path

from aria.application.services.mission_service import MissionService
from aria.domain.entities import ExecutionMode
from aria.domain.schedule import ScheduleRepoPort, WorkspaceLookupPort

_log = logging.getLogger("aria.scheduler")


class SchedulerService:
    """Polls due scheduled missions every 30s without external cron/worker costs."""

    def __init__(
        self,
        schedule_repo: ScheduleRepoPort,
        workspace_repo: WorkspaceLookupPort,
        mission_service: MissionService,
    ) -> None:
        self._schedules = schedule_repo
        self._workspaces = workspace_repo
        self._missions = mission_service
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop(), name="aria-cron-scheduler")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def trigger_once(self, sched_id: str) -> str:
        sched = await self._schedules.get(sched_id)
        if sched is None:
            raise KeyError("Schedule not found")
        ws = await self._workspaces.get(sched.workspace_id)
        if ws is None:
            await self._schedules.mark_ran(sched.id, "workspace_missing")
            raise KeyError("Parent workspace not found")
        mission = await self._missions.dispatch_mission(
            sched.workspace_id,
            Path(ws["path"]),
            sched.prompt,
            ExecutionMode(sched.mode),
            engine=sched.engine,
        )
        await self._schedules.mark_ran(sched.id, f"started:{mission.id}")
        return mission.id

    async def _loop(self) -> None:
        while True:
            try:
                for sched in await self._schedules.list_due():
                    try:
                        await self.trigger_once(sched.id)
                    except Exception as exc:
                        _log.warning("Scheduled mission %s failed to start: %s", sched.id, exc)
                        await self._schedules.mark_ran(sched.id, f"error:{type(exc).__name__}")
            except Exception as exc:
                _log.debug("Scheduler tick skipped: %s", exc)
            await asyncio.sleep(30)
