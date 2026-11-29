"""Pure domain models & Tier-Weighted Round-Robin scheduler for Antigravity CLI profiles."""

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum


class ACPProfileTier(StrEnum):
    PRO = "pro"
    PLUS = "plus"
    STANDARD = "standard"


class ACPProfileStatus(StrEnum):
    ACTIVE = "active"
    COOLDOWN = "cooldown"
    AUTH_REQUIRED = "auth_required"
    DISABLED = "disabled"


_TIER_WEIGHT: dict[ACPProfileTier, int] = {
    ACPProfileTier.PRO: 0,
    ACPProfileTier.PLUS: 1,
    ACPProfileTier.STANDARD: 2,
}

_AUTH_MARKERS = (
    "401",
    "unauthenticated",
    "login required",
    "not signed in",
    "token expired",
    "invalid credentials",
    "re-authenticate",
    "oauth",
)
_QUOTA_MARKERS = (
    "resource_exhausted",
    "quota exceeded",
    "exceeded your current quota",
    "quota exhausted",
    "daily limit",
    "credit limit",
    "usage limit",
)
_RATE_MARKERS = (
    "429",
    "503",
    "too many requests",
    "rate limit",
    "rate_limit",
    "overloaded",
    "temporarily unavailable",
)


@dataclass
class ACPProfile:
    id: str
    label: str
    tier: ACPProfileTier
    app_data_dir: str
    priority: int = 50
    enabled: bool = True
    status: ACPProfileStatus = ACPProfileStatus.ACTIVE
    requests_count: int = 0
    consecutive_failures: int = 0
    cooldown_until: datetime | None = None
    last_used_at: datetime | None = None
    last_error: str | None = None


@dataclass(frozen=True)
class ACPFailureDecision:
    category: str
    next_status: ACPProfileStatus
    cooldown_seconds: float


def classify_acp_error(
    error_text: str, rate_limit_s: int = 900, quota_s: int = 3600
) -> ACPFailureDecision:
    low = error_text.lower()
    if any(m in low for m in _AUTH_MARKERS):
        return ACPFailureDecision("auth_required", ACPProfileStatus.AUTH_REQUIRED, 0.0)
    if any(m in low for m in _QUOTA_MARKERS):
        return ACPFailureDecision("quota_exhausted", ACPProfileStatus.COOLDOWN, float(quota_s))
    if any(m in low for m in _RATE_MARKERS):
        return ACPFailureDecision("rate_limit", ACPProfileStatus.COOLDOWN, float(rate_limit_s))
    return ACPFailureDecision("transient_error", ACPProfileStatus.COOLDOWN, 300.0)


def select_next_acp_profile(
    profiles: list[ACPProfile],
    now: datetime,
    exclude_ids: set[str] | None = None,
) -> ACPProfile | None:
    """Picks next healthy profile using Tier-Weighted LRU Round-Robin (Pro RR -> Plus RR)."""
    excluded = exclude_ids or set()
    candidates: list[ACPProfile] = []
    for p in profiles:
        if not p.enabled or p.id in excluded:
            continue
        if p.status in (ACPProfileStatus.DISABLED, ACPProfileStatus.AUTH_REQUIRED):
            continue
        if p.status == ACPProfileStatus.COOLDOWN and p.cooldown_until is not None and p.cooldown_until > now:
            continue
        candidates.append(p)
    if not candidates:
        return None
    epoch = datetime.min.replace(tzinfo=UTC)
    candidates.sort(
        key=lambda p: (
            _TIER_WEIGHT.get(p.tier, 2),
            p.last_used_at or epoch,
            p.requests_count,
            -p.priority,
            p.id,
        )
    )
    return candidates[0]
