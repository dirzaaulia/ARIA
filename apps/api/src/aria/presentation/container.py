"""Dependency container & hybrid Postgres+WebSocket EventBus."""

import logging
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from fastapi import WebSocket

from aria.application.context.context_engine import ContextEngine, resolve_context_budget
from aria.application.orchestration.langgraph_engine import LangGraphOrchestrator
from aria.application.orchestration.strategies import OrchestrationStrategy
from aria.application.quality.quality_gate import QualityGateService
from aria.application.services.compaction import ConversationCompactor
from aria.application.services.conversation_service import ConversationService
from aria.application.services.mission_service import MissionService
from aria.application.services.scheduler_service import SchedulerService
from aria.domain.events import DomainEvent, EventKind
from aria.domain.work_privacy import is_local_database_url
from aria.infrastructure.acp.antigravity_adapter import AntigravityACPAdapter
from aria.infrastructure.acp.opencode_adapter import OpenCodeACPAdapter
from aria.infrastructure.agent.native_coding_agent import NativeCodingAgent
from aria.infrastructure.android.android_toolkit import AndroidAndStackVerifier
from aria.infrastructure.config.settings import Settings, get_settings
from aria.infrastructure.git.worktree_manager import GitWorktreeManager
from aria.infrastructure.llm.discovery_engine import ModelDiscoveryEngine
from aria.infrastructure.llm.maintenance_worker import ModelMaintenanceWorker
from aria.infrastructure.llm.qualification import ModelQualificationService
from aria.infrastructure.llm.zero_cost_router import ZeroCostLLMRouter
from aria.infrastructure.mcp.mcp_registry import MCPRegistry
from aria.infrastructure.persistence.acp_profile_repo import PostgresACPProfileRepo
from aria.infrastructure.persistence.auth_session_repo import AuthSessionRepo
from aria.infrastructure.persistence.conversation_repo import PostgresConversationRepo
from aria.infrastructure.persistence.database import DatabaseManager
from aria.infrastructure.persistence.mission_repo import PostgresMissionRepo
from aria.infrastructure.persistence.model_registry_repo import PostgresModelRegistryRepo
from aria.infrastructure.persistence.pgvector_memory import PgVectorMemoryRepo
from aria.infrastructure.persistence.webauthn_repo import WebAuthnRepo
from aria.infrastructure.persistence.workspace_repo import (
    PostgresApprovalRepo,
    PostgresWorkspaceRepo,
)
from aria.infrastructure.telemetry.otel_postgres import OTelPostgresRecorder


class LiveEventBus:
    """Persists domain events to Postgres and pushes live JSON payloads over WebSockets."""

    def __init__(self, mission_repo: PostgresMissionRepo) -> None:
        self._repo = mission_repo
        self._clients: set[WebSocket] = set()

    def connect(self, ws: WebSocket) -> None:
        self._clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    async def publish(self, event: DomainEvent) -> None:
        if event.kind != EventKind.MESSAGE_DELTA:
            await self._repo.append_event(event)
        msg: dict[str, Any] = {
            "mission_id": event.mission_id,
            "kind": event.kind.value,
            "agent_role": event.agent_role,
            "payload": event.payload,
            "timestamp": event.timestamp.isoformat(),
        }
        dead: list[WebSocket] = []
        for ws in list(self._clients):
            try:
                await ws.send_json(msg)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients.discard(ws)


class AppContainer:
    """Wires Clean Architecture dependencies for FastAPI lifespan."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.db = DatabaseManager(self.settings)
        self.mission_repo = PostgresMissionRepo(self.db.session_factory)
        self.conversation_repo = PostgresConversationRepo(self.db.session_factory)
        self.approval_repo = PostgresApprovalRepo(self.db.session_factory)
        self.workspace_repo = PostgresWorkspaceRepo(self.db.session_factory)
        self.memory_repo = PgVectorMemoryRepo(
            self.db.session_factory, self.settings.embed_model_name, is_sqlite=self.db.is_sqlite
        )
        self.model_registry_repo = PostgresModelRegistryRepo(self.db.session_factory)
        self.acp_profile_repo = PostgresACPProfileRepo(self.db.session_factory)
        self.auth_session_repo = AuthSessionRepo(self.db.session_factory)
        self.webauthn_repo = WebAuthnRepo(self.db.session_factory)
        from aria.infrastructure.persistence.schedule_repo import ScheduleRepo

        self.schedule_repo = ScheduleRepo(self.db.session_factory)
        self.telemetry = OTelPostgresRecorder(self.db.session_factory)
        self.event_bus = LiveEventBus(self.mission_repo)

        privacy = self.settings.build_work_privacy_config()
        self.mcp_registry = MCPRegistry(self.settings.mcp_config_path, privacy=privacy)
        self.acp_gateway = AntigravityACPAdapter(
            self.settings, mcp_registry=self.mcp_registry, profile_repo=self.acp_profile_repo
        )
        self.opencode_gateway = OpenCodeACPAdapter(self.settings)
        self.llm_router = ZeroCostLLMRouter(self.settings, registry=self.model_registry_repo)
        self.native_agent = NativeCodingAgent(self.settings, self.llm_router, mcp_registry=self.mcp_registry)
        self.model_discovery = ModelDiscoveryEngine(self.settings, registry=self.model_registry_repo)
        self.model_qualifier = ModelQualificationService(self.settings, registry=self.model_registry_repo)
        self.model_maintenance = ModelMaintenanceWorker(
            self.settings, self.model_discovery, self.model_qualifier, self.model_registry_repo
        )
        self.verifier = AndroidAndStackVerifier()
        self.worktrees = GitWorktreeManager(
            self.settings.worktree_folder_name,
            protected_branches=privacy.protected_branches if privacy.enabled else frozenset(),
        )

        self.context_engine = ContextEngine(
            self.memory_repo, default_budget_chars=resolve_context_budget(privacy.strict_local_only)
        )
        self.compactor = ConversationCompactor(self.llm_router)
        self.strategy = OrchestrationStrategy(self.llm_router)
        self.quality_gate = QualityGateService(self.verifier, self.worktrees, self.llm_router)
        self.mission_service: MissionService | None = None
        self.conversation_service: ConversationService | None = None
        self.scheduler_service: SchedulerService | None = None

    async def startup(self) -> None:
        privacy = self.settings.build_work_privacy_config()
        if privacy.enabled and not is_local_database_url(self.settings.database_url):
            raise RuntimeError(
                "Work Privacy Mode requires a local PostgreSQL host (127.0.0.1 / localhost). "
                "Refusing remote database connection."
            )
        checkpointer = await self.db.startup()

        async def _wait_perm(req: Any) -> bool:
            assert self.mission_service is not None
            return await self.mission_service.wait_for_tool_permission(req)

        orchestrator = LangGraphOrchestrator(
            checkpointer=checkpointer,
            context_engine=self.context_engine,
            strategy=self.strategy,
            agent_gateway=self.acp_gateway,
            llm_router=self.llm_router,
            quality_gate=self.quality_gate,
            approvals=self.approval_repo,
            event_bus=self.event_bus,
            telemetry=self.telemetry,
            memory=self.memory_repo,
            permission_waiter=_wait_perm,
            native_agent=self.native_agent,
            opencode_agent=self.opencode_gateway,
        )
        self.mission_service = MissionService(
            repo=self.mission_repo,
            approvals=self.approval_repo,
            workspaces=self.worktrees,
            strategy=self.strategy,
            orchestrator=orchestrator,
            event_bus=self.event_bus,
            convs=self.conversation_repo,
        )
        self.conversation_service = ConversationService(
            convs=self.conversation_repo,
            missions=self.mission_service,
            workspaces=self.worktrees,
            compactor=self.compactor,
        )
        await self.acp_profile_repo.seed_default_profiles(self.settings)
        await self.acp_profile_repo.enforce_single_active()
        from aria.presentation.auth import session_auth_store

        session_auth_store.attach_repo(self.auth_session_repo)
        await self.auth_session_repo.prune_expired(datetime.now(UTC))
        await self.mission_service.reconcile_orphaned_missions()
        self.scheduler_service = SchedulerService(
            self.schedule_repo, self.workspace_repo, self.mission_service
        )
        await self.scheduler_service.start()
        self.model_maintenance.start()
        if self.settings.api_token:
            code = session_auth_store.issue_magic_code()
            base = self.settings.public_url.rstrip("/") or "http://localhost:3000"
            logging.getLogger("aria.auth").info("One-click Magic Login URL: %s/?magic=%s", base, code)

    async def shutdown(self) -> None:
        from aria.presentation.auth import session_auth_store

        session_auth_store.detach_repo(self.auth_session_repo)
        if self.scheduler_service is not None:
            await self.scheduler_service.stop()
        await self.model_maintenance.stop()
        await self.acp_gateway.shutdown()
        if self.mission_service is not None:
            await self.mission_service.shutdown()
        await self.db.shutdown()


def serialize_dataclass(obj: Any) -> dict[str, Any]:
    return asdict(obj)
