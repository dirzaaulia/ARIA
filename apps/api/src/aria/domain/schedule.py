"""Pure domain entities and 5-field cron next-run calculator for scheduled missions."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol


@dataclass(frozen=True)
class ScheduledMission:
    id: str
    name: str
    workspace_id: str
    prompt: str
    cron_expr: str
    mode: str = "mission"
    engine: str = "auto"
    enabled: bool = True
    last_status: str = ""
    last_run_at: datetime | None = None
    next_run_at: datetime | None = None


class WorkspaceLookupPort(Protocol):
    async def get(self, workspace_id: str) -> dict[str, Any] | None: ...


class ScheduleRepoPort(Protocol):
    async def get(self, sched_id: str) -> ScheduledMission | None: ...
    async def list_due(self, now: datetime | None = None) -> list[ScheduledMission]: ...
    async def mark_ran(self, sched_id: str, status_text: str) -> None: ...


def _matches_field(expr: str, value: int, max_val: int) -> bool:
    for part in expr.split(","):
        s = part.strip()
        if s == "*":
            return True
        if s.startswith("*/") and s[2:].isdigit():
            step = int(s[2:])
            if step > 0 and value % step == 0:
                return True
        elif s.isdigit() and 0 <= int(s) <= max_val and int(s) == value:
            return True
    return False


def compute_next_run(cron_expr: str, after: datetime | None = None) -> datetime:
    """Compute next UTC datetime matching a 5-field cron (`min hour dom month dow`)."""
    fields = cron_expr.strip().split()
    if len(fields) != 5:
        raise ValueError("Cron expression must have 5 fields (e.g. '0 8 * * *' or '*/15 * * * *').")
    m_f, h_f, dom_f, mon_f, dow_f = fields
    base = (after or datetime.now(UTC)).astimezone(UTC).replace(second=0, microsecond=0) + timedelta(
        minutes=1
    )
    for offset in range(60 * 24 * 31):
        cand = base + timedelta(minutes=offset)
        dow = (cand.weekday() + 1) % 7
        if (
            _matches_field(m_f, cand.minute, 59)
            and _matches_field(h_f, cand.hour, 23)
            and _matches_field(dom_f, cand.day, 31)
            and _matches_field(mon_f, cand.month, 12)
            and _matches_field(dow_f, dow, 7)
        ):
            return cand
    raise ValueError(f"Could not find next occurrence within 31 days for '{cron_expr}'.")
