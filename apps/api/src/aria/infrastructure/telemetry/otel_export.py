"""Optional OTLP trace export with FastAPI, httpx and SQLAlchemy auto-instrumentation.

Off by default. Enabled only when ARIA_OTEL_EXPORTER_OTLP_ENDPOINT is set, and never in
Work Privacy Mode (telemetry must not leave the device there). Uses its own TracerProvider so
the Postgres span recorder in otel_postgres.py is unaffected.
"""

import logging

from fastapi import FastAPI
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor, SpanExporter
from sqlalchemy.ext.asyncio import AsyncEngine

from aria.infrastructure.config.settings import Settings

logger = logging.getLogger("aria.otel")

# Health probes and the event socket would otherwise dominate the trace volume.
_EXCLUDED_URLS = "health,api/ws"


def configure_otel_export(
    app: FastAPI,
    engine: AsyncEngine,
    settings: Settings,
    exporter: SpanExporter | None = None,
) -> TracerProvider | None:
    """Return the export provider (call .shutdown() on exit), or None when export is off."""
    endpoint = settings.otel_exporter_otlp_endpoint.strip()
    if not endpoint and exporter is None:
        return None
    if settings.work_privacy_mode:
        logger.warning("OTLP export ignored: Work Privacy Mode keeps telemetry on this device")
        return None

    provider = TracerProvider(resource=Resource.create({"service.name": settings.otel_service_name}))
    if exporter is not None:
        provider.add_span_processor(SimpleSpanProcessor(exporter))
    else:
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))

    FastAPIInstrumentor.instrument_app(app, tracer_provider=provider, excluded_urls=_EXCLUDED_URLS)
    HTTPXClientInstrumentor().instrument(tracer_provider=provider)
    SQLAlchemyInstrumentor().instrument(engine=engine.sync_engine, tracer_provider=provider)
    logger.info("OTLP trace export enabled for service %s", settings.otel_service_name)
    return provider


def shutdown_otel_export(app: FastAPI, provider: TracerProvider | None) -> None:
    if provider is None:
        return
    FastAPIInstrumentor.uninstrument_app(app)
    HTTPXClientInstrumentor().uninstrument()
    SQLAlchemyInstrumentor().uninstrument()
    provider.shutdown()
