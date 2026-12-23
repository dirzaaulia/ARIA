"""Pure domain models, lifecycle states, and trust-isolation policies for $0 LLM pools."""

import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from aria.domain.entities import AgentRole


class ModelLifecycle(StrEnum):
    DISCOVERED = "discovered"
    UNVERIFIED = "unverified"
    TESTED = "tested"
    QUALIFIED = "qualified"
    ACTIVE = "active"
    DEGRADED = "degraded"
    DISABLED = "disabled"
    RECHECK = "recheck"


class ModelTrustTier(StrEnum):
    TRUSTED = "trusted"
    UNTRUSTED_STEALTH = "untrusted_stealth"


class RoutingPolicy(StrEnum):
    HYBRID_ADAPTIVE = "hybrid_adaptive"
    SMART_RANK = "smart_rank"
    ROUND_ROBIN = "round_robin"
    LOWEST_LATENCY = "lowest_latency"


class WorkloadCategory(StrEnum):
    CODING = "coding"
    ARCHITECTURE = "architecture"
    REASONING = "reasoning"
    CODE_REVIEW = "code_review"
    TOOL_CALLING = "tool_calling"
    RESEARCH = "research"
    SUMMARIZATION = "summarization"
    CLASSIFICATION = "classification"
    VISION = "vision"
    FALLBACK = "fallback"


@dataclass
class RegisteredModel:
    id: str
    provider: str
    gateway: str
    model_id: str
    display_name: str
    upstream_model: str | None = None
    access_type: str = "free-tier"
    authentication: str = "api-key"
    trust_tier: ModelTrustTier = ModelTrustTier.TRUSTED
    capabilities: tuple[str, ...] = ()
    context_window: int | None = None
    max_output_tokens: int | None = None
    quota: dict[str, Any] = field(default_factory=dict)
    pricing: dict[str, float] = field(default_factory=lambda: {"input": 0.0, "output": 0.0})
    status: ModelLifecycle = ModelLifecycle.UNVERIFIED
    health_score: float = 100.0
    benchmark_score: float = 0.0
    category_scores: dict[str, float] = field(default_factory=dict)
    priority: int = 50
    discovery_source: str = ""
    last_verified: datetime | None = None
    consecutive_failures: int = 0
    avg_latency_ms: float = 0.0
    cooldown_until: datetime | None = None


class TrustIsolationPolicy:
    """Blocks untrusted stealth/anonymous models when private context or secrets appear."""

    _PRIVATE_MARKERS = re.compile(
        r"(Objective:.*Context:|AGENTS\.md|\.env|BEGIN [A-Z]+ PRIVATE KEY|"
        r"Bearer\s+[A-Za-z0-9._-]+|AIza[0-9A-Za-z_-]{20}|gsk_[0-9A-Za-z]{20}|sk-or-v1-)",
        re.IGNORECASE | re.DOTALL,
    )

    @classmethod
    def contains_private_context(cls, system: str, prompt: str) -> bool:
        return bool(cls._PRIVATE_MARKERS.search(f"{system}\n{prompt}"))

    @classmethod
    def is_allowed(cls, model: RegisteredModel, has_private_context: bool) -> bool:
        return not (model.trust_tier == ModelTrustTier.UNTRUSTED_STEALTH and has_private_context)


def role_to_category(role: AgentRole) -> WorkloadCategory:
    mapping = {
        AgentRole.PLANNER: WorkloadCategory.ARCHITECTURE,
        AgentRole.IMPLEMENTER: WorkloadCategory.CODING,
        AgentRole.DEBUGGER: WorkloadCategory.CODING,
        AgentRole.ANDROID_SPECIALIST: WorkloadCategory.CODING,
        AgentRole.TEST_ENGINEER: WorkloadCategory.CODING,
        AgentRole.CODE_REVIEWER: WorkloadCategory.CODE_REVIEW,
        AgentRole.SECURITY_REVIEWER: WorkloadCategory.CODE_REVIEW,
        AgentRole.RESEARCHER: WorkloadCategory.RESEARCH,
    }
    return mapping.get(role, WorkloadCategory.FALLBACK)
