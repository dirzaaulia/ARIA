"""PostgreSQL implementation of ModelRegistryPort."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from aria.domain.model_registry import ModelLifecycle, ModelTrustTier, RegisteredModel
from aria.infrastructure.persistence.models import ModelRegistryModel


def _to_entity(m: ModelRegistryModel) -> RegisteredModel:
    return RegisteredModel(
        id=m.id,
        provider=m.provider,
        gateway=m.gateway,
        model_id=m.model_id,
        display_name=m.display_name,
        upstream_model=m.upstream_model,
        access_type=m.access_type,
        authentication=m.authentication,
        trust_tier=ModelTrustTier(m.trust_tier),
        capabilities=tuple(m.capabilities or []),
        context_window=m.context_window,
        max_output_tokens=m.max_output_tokens,
        quota=dict(m.quota or {}),
        pricing=dict(m.pricing or {"input": 0.0, "output": 0.0}),
        status=ModelLifecycle(m.status),
        health_score=float(m.health_score),
        benchmark_score=float(m.benchmark_score),
        category_scores=dict(m.category_scores or {}),
        priority=int(m.priority),
        discovery_source=m.discovery_source,
        last_verified=m.last_verified,
        consecutive_failures=int(m.consecutive_failures),
        avg_latency_ms=float(m.avg_latency_ms),
        cooldown_until=m.cooldown_until,
    )


class PostgresModelRegistryRepo:
    """Stores discovered, qualified, and ranked $0 LLM models in PostgreSQL."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    async def upsert_many(self, models: list[RegisteredModel]) -> int:
        if not models:
            return 0
        now = datetime.now(UTC)
        count = 0
        async with self._sf() as s:
            for item in models:
                row = await s.get(ModelRegistryModel, item.id)
                if row is None:
                    s.add(
                        ModelRegistryModel(
                            id=item.id,
                            provider=item.provider,
                            gateway=item.gateway,
                            model_id=item.model_id,
                            display_name=item.display_name,
                            upstream_model=item.upstream_model,
                            access_type=item.access_type,
                            authentication=item.authentication,
                            trust_tier=item.trust_tier.value,
                            capabilities=list(item.capabilities),
                            context_window=item.context_window,
                            max_output_tokens=item.max_output_tokens,
                            quota=item.quota,
                            pricing=item.pricing,
                            status=item.status.value,
                            health_score=item.health_score,
                            benchmark_score=item.benchmark_score,
                            category_scores=item.category_scores,
                            priority=item.priority,
                            discovery_source=item.discovery_source,
                            last_verified=item.last_verified,
                            consecutive_failures=item.consecutive_failures,
                            avg_latency_ms=item.avg_latency_ms,
                            cooldown_until=item.cooldown_until,
                            updated_at=now,
                        )
                    )
                else:
                    row.display_name = item.display_name
                    row.capabilities = list(item.capabilities)
                    row.context_window = item.context_window or row.context_window
                    row.pricing = item.pricing
                    row.trust_tier = item.trust_tier.value
                    row.updated_at = now
                count += 1
            await s.commit()
        return count

    async def list_models(
        self, status: ModelLifecycle | None = None, gateway: str | None = None
    ) -> list[RegisteredModel]:
        stmt = select(ModelRegistryModel)
        if status is not None:
            stmt = stmt.where(ModelRegistryModel.status == status.value)
        if gateway is not None:
            stmt = stmt.where(ModelRegistryModel.gateway == gateway)
        stmt = stmt.order_by(
            desc(ModelRegistryModel.priority),
            desc(ModelRegistryModel.benchmark_score),
            desc(ModelRegistryModel.health_score),
        )
        async with self._sf() as s:
            rows = (await s.execute(stmt)).scalars().all()
        return [_to_entity(r) for r in rows]

    async def get_model(self, registry_id: str) -> RegisteredModel | None:
        async with self._sf() as s:
            row = await s.get(ModelRegistryModel, registry_id)
            return _to_entity(row) if row is not None else None

    async def update_health(
        self,
        registry_id: str,
        *,
        success: bool,
        latency_ms: float,
        status: ModelLifecycle | None = None,
        cooldown_seconds: float = 0.0,
    ) -> None:
        now = datetime.now(UTC)
        async with self._sf() as s:
            row = await s.get(ModelRegistryModel, registry_id)
            if row is None:
                return
            if success:
                row.consecutive_failures = 0
                row.health_score = min(100.0, row.health_score + 10.0)
                row.cooldown_until = None
                row.last_verified = now
                row.avg_latency_ms = (
                    latency_ms if row.avg_latency_ms <= 0 else (row.avg_latency_ms * 0.7 + latency_ms * 0.3)
                )
                if row.status == ModelLifecycle.DEGRADED.value:
                    row.status = ModelLifecycle.ACTIVE.value
            else:
                row.consecutive_failures += 1
                row.health_score = max(0.0, row.health_score - 20.0)
                if cooldown_seconds > 0:
                    row.cooldown_until = now + timedelta(seconds=cooldown_seconds)
                if status is not None:
                    row.status = status.value
            row.updated_at = now
            await s.commit()

    async def update_qualification(
        self,
        registry_id: str,
        *,
        status: ModelLifecycle,
        benchmark_score: float,
        category_scores: dict[str, float],
        avg_latency_ms: float,
        preserve_benchmark: bool = False,
        health_score: float | None = None,
    ) -> None:
        now = datetime.now(UTC)
        async with self._sf() as s:
            row = await s.get(ModelRegistryModel, registry_id)
            if row is None:
                return
            row.status = status.value
            if health_score is not None:
                row.health_score = health_score
            elif preserve_benchmark:
                row.health_score = max(10.0, float(row.health_score) - 25.0)
            else:
                row.health_score = 100.0
            if not preserve_benchmark:
                row.benchmark_score = benchmark_score
                row.category_scores = category_scores
                row.avg_latency_ms = avg_latency_ms
                row.last_verified = now
            row.updated_at = now
            await s.commit()

    async def set_enabled(self, registry_id: str, enabled: bool) -> RegisteredModel | None:
        now = datetime.now(UTC)
        async with self._sf() as s:
            row = await s.get(ModelRegistryModel, registry_id)
            if row is None:
                return None
            row.status = ModelLifecycle.ACTIVE.value if enabled else ModelLifecycle.DISABLED.value
            row.updated_at = now
            await s.commit()
            return _to_entity(row)
