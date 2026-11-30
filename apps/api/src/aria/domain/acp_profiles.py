"""Pure domain models & Policy-Safe Single-Active scheduler for Antigravity CLI profiles."""

import json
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


class QuotaHealth(StrEnum):
    HEALTHY = "healthy"
    LOW = "low"
    EXHAUSTED = "exhausted"
    AUTH_REQUIRED = "auth_required"


SOFT_QUOTA_LIMITS: dict[ACPProfileTier, int] = {
    ACPProfileTier.PRO: 40,
    ACPProfileTier.PLUS: 20,
    ACPProfileTier.STANDARD: 15,
}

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


@dataclass(frozen=True)
class ACPQuotaHealth:
    health: QuotaHealth
    soft_limit: int
    usage_ratio: float
    warning: str | None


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


def _in_active_cooldown(profile: ACPProfile, now: datetime) -> bool:
    return (
        profile.status == ACPProfileStatus.COOLDOWN
        and profile.cooldown_until is not None
        and profile.cooldown_until > now
    )


def compute_quota_health(profile: ACPProfile, now: datetime) -> ACPQuotaHealth:
    soft_limit = SOFT_QUOTA_LIMITS.get(profile.tier, 20)
    usage_ratio = round(min(1.0, profile.requests_count / soft_limit), 2)
    if profile.status == ACPProfileStatus.AUTH_REQUIRED:
        return ACPQuotaHealth(
            health=QuotaHealth.AUTH_REQUIRED,
            soft_limit=soft_limit,
            usage_ratio=usage_ratio,
            warning="Login required (run agy acp --login)",
        )
    if _in_active_cooldown(profile, now) and profile.cooldown_until is not None:
        return ACPQuotaHealth(
            health=QuotaHealth.EXHAUSTED,
            soft_limit=soft_limit,
            usage_ratio=usage_ratio,
            warning=f"Cooldown active until {profile.cooldown_until.astimezone(UTC).strftime('%H:%M UTC')}",
        )
    if profile.consecutive_failures > 0:
        return ACPQuotaHealth(
            health=QuotaHealth.LOW,
            soft_limit=soft_limit,
            usage_ratio=usage_ratio,
            warning="Recent throttle/error — consider switching account",
        )
    if profile.requests_count >= int(soft_limit * 0.75):
        return ACPQuotaHealth(
            health=QuotaHealth.LOW,
            soft_limit=soft_limit,
            usage_ratio=usage_ratio,
            warning=f"Usage {profile.requests_count}/{soft_limit} — quota may be getting low",
        )
    return ACPQuotaHealth(
        health=QuotaHealth.HEALTHY,
        soft_limit=soft_limit,
        usage_ratio=usage_ratio,
        warning=None,
    )


def pick_primary_active_profile(profiles: list[ACPProfile]) -> ACPProfile | None:
    """Deterministically selects the single primary enabled profile (no LRU rotation)."""
    enabled = [p for p in profiles if p.enabled]
    if not enabled:
        return None
    enabled.sort(key=lambda p: (_TIER_WEIGHT.get(p.tier, 2), -p.priority, p.id))
    return enabled[0]


def select_active_acp_profile(profiles: list[ACPProfile], now: datetime) -> ACPProfile | None:
    """Returns the single active profile ONLY if healthy and ready for execution."""
    primary = pick_primary_active_profile(profiles)
    if primary is None:
        return None
    if primary.status in (ACPProfileStatus.DISABLED, ACPProfileStatus.AUTH_REQUIRED):
        return None
    if _in_active_cooldown(primary, now):
        return None
    return primary


def parse_profile_specs(raw: str) -> list[ACPProfile]:
    raw_s = raw.strip()
    if not raw_s:
        return []
    out: list[ACPProfile] = []
    if raw_s.startswith("["):
        for item in json.loads(raw_s):
            if not isinstance(item, dict) or not item.get("id"):
                continue
            tier = ACPProfileTier(str(item.get("tier", "pro")).lower())
            out.append(
                ACPProfile(
                    id=str(item["id"]).strip(),
                    label=str(item.get("label") or item["id"]),
                    tier=tier,
                    app_data_dir=str(item.get("app_data_dir") or item["id"]),
                    priority=int(item.get("priority", 80 if tier == ACPProfileTier.PRO else 50)),
                    enabled=(len(out) == 0),
                )
            )
        return out
    for part in raw_s.split(","):
        segs = [s.strip() for s in part.strip().split(":")]
        if len(segs) < 3:
            continue
        pid, raw_tier, app_dir = segs[0], segs[1].lower(), segs[2]
        tier = ACPProfileTier(raw_tier)
        out.append(
            ACPProfile(
                id=pid,
                label=segs[3] if len(segs) > 3 else pid,
                tier=tier,
                app_data_dir=app_dir,
                priority=80 if tier == ACPProfileTier.PRO else 50,
                enabled=(len(out) == 0),
            )
        )
    return out
