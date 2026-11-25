"""OpenTelemetry-compatible tracer persisted directly in PostgreSQL JSONB ($0, zero ClickHouse/Redis)."""

import uuid
from datetime import UTC, datetime
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from aria.infrastructure.persistence.models import OtelSpanModel

_provider = TracerProvider()
trace.set_tracer_provider(_provider)
_otel_tracer = trace.get_tracer("aria.control_plane")


class OTelPostgresRecorder:
    """Implements TelemetryPort by recording OTel spans into PostgreSQL."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    @property
    def tracer(self) -> trace.Tracer:
        return _otel_tracer

    async def record_span(
        self,
        mission_id: str,
        name: str,
        attributes: dict[str, Any],
        duration_ms: float,
        status: str = "ok",
    ) -> None:
        span_id = uuid.uuid4().hex[:16]
        async with self._sf() as s:
            s.add(
                OtelSpanModel(
                    id=span_id,
                    mission_id=mission_id,
                    name=name,
                    status=status,
                    duration_ms=max(0, int(duration_ms)),
                    attributes=attributes,
                    created_at=datetime.now(UTC),
                )
            )
            await s.commit()

    async def list_spans(self, mission_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        async with self._sf() as s:
            stmt = select(OtelSpanModel)
            if mission_id:
                stmt = stmt.where(OtelSpanModel.mission_id == mission_id)
            stmt = stmt.order_by(desc(OtelSpanModel.created_at)).limit(limit)
            rows = (await s.execute(stmt)).scalars().all()
            return [
                {
                    "id": r.id,
                    "mission_id": r.mission_id,
                    "name": r.name,
                    "status": r.status,
                    "duration_ms": r.duration_ms,
                    "attributes": r.attributes,
                    "created_at": r.created_at.isoformat(),
                }
                for r in rows
            ]
