"""OpenTelemetry-compatible tracer persisted directly in PostgreSQL JSONB ($0, zero ClickHouse/Redis)."""

import uuid
from datetime import UTC, datetime
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.trace import Status, StatusCode
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from aria.domain.dlp import redact_payload
from aria.infrastructure.persistence.models import OtelSpanModel

_provider = TracerProvider()
trace.set_tracer_provider(_provider)
_otel_tracer = trace.get_tracer("aria.control_plane")


class OTelPostgresRecorder:
    """Implements TelemetryPort by creating real OTel spans and persisting them to PostgreSQL."""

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
        clean_attrs = redact_payload(attributes)
        with _otel_tracer.start_as_current_span(name) as span:
            span.set_attribute("aria.mission_id", mission_id)
            for k, v in clean_attrs.items():
                if isinstance(v, (str, bool, int, float)):
                    span.set_attribute(f"aria.{k}", v)
            if status != "ok":
                span.set_status(Status(StatusCode.ERROR, status))
            ctx = span.get_span_context()
            enriched = {
                **clean_attrs,
                "_otel": {
                    "trace_id": format(ctx.trace_id, "032x"),
                    "span_id": format(ctx.span_id, "016x"),
                },
            }

        span_id = uuid.uuid4().hex[:16]
        async with self._sf() as s:
            s.add(
                OtelSpanModel(
                    id=span_id,
                    mission_id=mission_id,
                    name=name,
                    status=status,
                    duration_ms=max(0, int(duration_ms)),
                    attributes=enriched,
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
