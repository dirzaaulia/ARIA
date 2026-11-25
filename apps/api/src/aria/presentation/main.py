"""FastAPI Application Factory with PostgreSQL + LangGraph lifespan."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from aria.infrastructure.config.settings import Settings, get_settings
from aria.presentation.container import AppContainer
from aria.presentation.routers import conversations, missions, ops, workspaces


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    container = AppContainer(cfg)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        app.state.container = container
        await container.startup()
        try:
            yield
        finally:
            await container.shutdown()

    app = FastAPI(
        title="A.R.I.A. Control Plane API",
        version="2.0.0",
        description="Local-First Multi-Agent Engineering Control Plane ($0 Clean Architecture)",
        lifespan=lifespan,
    )

    origins = [o.strip() for o in cfg.cors_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(missions.router)
    app.include_router(conversations.router)
    app.include_router(workspaces.router)
    app.include_router(ops.router)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "healthy", "service": "aria-control-plane", "version": "2.0.0"}

    return app


app = create_app()
