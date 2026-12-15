"""FastAPI Application Factory with PostgreSQL + LangGraph lifespan."""

import sys
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from opentelemetry.sdk.trace import TracerProvider
from sqlalchemy import text

from aria.infrastructure.config.settings import Settings, get_settings
from aria.infrastructure.telemetry.logging_config import (
    configure_structured_logging,
    request_id_var,
)
from aria.infrastructure.telemetry.otel_export import configure_otel_export, shutdown_otel_export
from aria.presentation.auth import verify_api_token
from aria.presentation.container import AppContainer
from aria.presentation.middleware import (
    SlidingWindowRateLimiter,
    security_and_rate_limit_middleware,
)
from aria.presentation.routers import (
    acp_profiles,
    android_ops,
    auth_routes,
    conversations,
    github_pr,
    github_repos,
    missions,
    openai_gateway,
    ops,
    passkey_routes,
    schedules,
    system_diag,
    voice,
    workspaces,
)


def create_app(settings: Settings | None = None) -> FastAPI:
    configure_structured_logging()
    cfg = settings or get_settings()
    container = AppContainer(cfg)

    otel_provider: list[TracerProvider | None] = [None]

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        app.state.container = container
        await container.startup()
        try:
            yield
        finally:
            await container.shutdown()
            shutdown_otel_export(app, otel_provider[0])

    app = FastAPI(
        title="A.R.I.A. Control Plane API",
        version="2.0.0",
        description="Local-First Multi-Agent Engineering Control Plane ($0 Clean Architecture)",
        lifespan=lifespan,
    )

    otel_provider[0] = configure_otel_export(app, container.db.engine, cfg)
    origins = [o.strip() for o in cfg.cors_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        allow_private_network=True,
    )

    limiter = SlidingWindowRateLimiter(max_requests=30, window_seconds=60.0)
    auth_limiter = SlidingWindowRateLimiter(max_requests=10, window_seconds=60.0)

    @app.middleware("http")
    async def attach_request_id(request: Request, call_next: Any) -> Response:
        req_id = request.headers.get("X-Request-ID") or f"req-{uuid.uuid4().hex[:10]}"
        token = request_id_var.set(req_id)
        try:
            response = await security_and_rate_limit_middleware(
                request, call_next, limiter, auth_limiter=auth_limiter
            )
            response.headers["X-Request-ID"] = req_id
            return response
        finally:
            request_id_var.reset(token)

    app.include_router(auth_routes.router)
    app.include_router(passkey_routes.public_router)
    app.include_router(passkey_routes.protected_router)
    app.include_router(openai_gateway.router)
    app.include_router(ops.ws_router)
    auth_deps = [Depends(verify_api_token)]
    for router in (
        missions.router,
        conversations.router,
        workspaces.router,
        ops.router,
        acp_profiles.router,
        android_ops.router,
        github_pr.router,
        github_repos.router,
        schedules.router,
        system_diag.router,
        voice.router,
    ):
        app.include_router(router, dependencies=auth_deps)

    @app.get("/health")
    async def health(request: Request) -> dict[str, object]:
        c: AppContainer = request.app.state.container
        return {
            "status": "healthy",
            "service": "aria-control-plane",
            "version": "2.0.0",
            "os": sys.platform,
            "work_privacy_mode": c.settings.work_privacy_mode,
            "strict_local_only": c.settings.work_strict_local_only,
        }

    @app.get("/health/ready")
    async def health_ready(request: Request, response: Response) -> dict[str, object]:
        c: AppContainer = request.app.state.container
        is_sqlite = bool(getattr(c.db, "is_sqlite", False))
        db_ok = False
        pgvector_ok = False
        try:
            async with c.db.session_factory() as session:
                await session.execute(text("SELECT 1"))
                db_ok = True
                if not is_sqlite:
                    ext = await session.scalar(
                        text("SELECT extname FROM pg_extension WHERE extname = 'vector'")
                    )
                    pgvector_ok = ext == "vector"
        except Exception:
            db_ok = False
        ready = db_ok and (is_sqlite or pgvector_ok) and c.db.checkpointer is not None
        if not ready:
            response.status_code = 503
        payload: dict[str, object] = {
            "status": "ready" if ready else "degraded",
            "database": db_ok,
            "pgvector": pgvector_ok,
            "checkpointer": c.db.checkpointer is not None,
        }
        if is_sqlite:
            payload["backend"] = "sqlite"
        return payload

    return app


app = create_app()
