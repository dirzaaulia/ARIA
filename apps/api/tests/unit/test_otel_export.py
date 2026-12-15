"""Optional OTLP export: off by default, private in Work Privacy Mode, instruments when on."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sqlalchemy.ext.asyncio import create_async_engine

from aria.infrastructure.config.settings import Settings
from aria.infrastructure.telemetry.otel_export import configure_otel_export, shutdown_otel_export
from aria.presentation.main import create_app

ENDPOINT = "http://127.0.0.1:9/v1/traces"  # discard port: nothing is ever exported in tests


def _settings(**kw: object) -> Settings:
    return Settings(database_url="sqlite:///:memory:", **kw)  # type: ignore[arg-type]


def _probe_app() -> FastAPI:
    app = FastAPI()

    @app.get("/ping")
    async def ping() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/health")
    async def health() -> dict[str, bool]:
        return {"ok": True}

    return app


def test_export_is_off_without_endpoint() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    assert configure_otel_export(_probe_app(), engine, _settings()) is None
    assert not HTTPXClientInstrumentor().is_instrumented_by_opentelemetry


def test_work_privacy_mode_never_exports() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    cfg = _settings(otel_exporter_otlp_endpoint=ENDPOINT, work_privacy_mode=True)
    assert configure_otel_export(_probe_app(), engine, cfg) is None
    assert configure_otel_export(_probe_app(), engine, cfg, exporter=InMemorySpanExporter()) is None
    assert not HTTPXClientInstrumentor().is_instrumented_by_opentelemetry


def test_enabled_export_records_requests_and_skips_health() -> None:
    exporter = InMemorySpanExporter()
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    app = _probe_app()
    provider = configure_otel_export(app, engine, _settings(otel_service_name="aria-test"), exporter)
    assert provider is not None
    assert HTTPXClientInstrumentor().is_instrumented_by_opentelemetry
    try:
        with TestClient(app) as client:
            client.get("/health")
            client.get("/ping")
        spans = exporter.get_finished_spans()
        assert any("/ping" in s.name for s in spans)
        assert not any("/health" in s.name for s in spans)
        assert {str(s.resource.attributes["service.name"]) for s in spans} == {"aria-test"}
    finally:
        shutdown_otel_export(app, provider)
    assert not HTTPXClientInstrumentor().is_instrumented_by_opentelemetry


def test_create_app_wires_and_releases_instrumentation(tmp_path: Path) -> None:
    cfg = Settings(
        database_url=f"sqlite:///{(tmp_path / 'o.db').as_posix()}",
        api_token="",
        require_auth_on_remote=False,
        otel_exporter_otlp_endpoint=ENDPOINT,
    )
    with TestClient(create_app(cfg)) as client:
        assert client.get("/health").status_code == 200
        assert HTTPXClientInstrumentor().is_instrumented_by_opentelemetry
    assert not HTTPXClientInstrumentor().is_instrumented_by_opentelemetry
