"""Unit tests for Zero-Clone CLI, Embedded SQLite DB/Memory/Checkpointer & PNA CORS."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aria.cli import build_pair_url, ensure_local_env
from aria.domain.entities import Conversation, ConversationMessage
from aria.domain.work_privacy import is_local_database_url
from aria.infrastructure.config.settings import Settings
from aria.infrastructure.persistence.acp_profile_repo import PostgresACPProfileRepo
from aria.infrastructure.persistence.conversation_repo import PostgresConversationRepo
from aria.infrastructure.persistence.database import DatabaseManager
from aria.infrastructure.persistence.pgvector_memory import PgVectorMemoryRepo
from aria.infrastructure.persistence.workspace_repo import PostgresWorkspaceRepo
from aria.presentation.main import create_app


@pytest.mark.asyncio
async def test_embedded_sqlite_database_memory_and_checkpointer(tmp_path: Path) -> None:
    db_file = tmp_path / "aria.db"
    cfg = Settings(database_url=f"sqlite:///{db_file.as_posix()}", work_privacy_mode=True)
    assert is_local_database_url(cfg.database_url) is True
    assert cfg.is_sqlite is True

    db = DatabaseManager(cfg)
    ckpt = await db.startup()
    try:
        assert db.is_sqlite is True
        assert db.checkpointer is ckpt
        assert db_file.exists()

        ws_repo = PostgresWorkspaceRepo(db.session_factory)
        ws = await ws_repo.upsert("office-app", "Office App", str(tmp_path / "app"), stack="android-kmp")
        assert ws["id"] == "office-app"

        conv_repo = PostgresConversationRepo(db.session_factory)
        conv = Conversation(id="conv-1", workspace_id="office-app", title="Check Gradle")
        await conv_repo.create_conversation(conv)
        msg: ConversationMessage = await conv_repo.append_message("conv-1", "user", "Check build")
        assert msg.created_at.tzinfo is UTC
        assert msg.created_at <= datetime.now(UTC)

        prof_repo = PostgresACPProfileRepo(db.session_factory)
        await prof_repo.seed_default_profiles(cfg)
        profs = await prof_repo.list_profiles()
        assert len(profs) == 1

        mem_repo = PgVectorMemoryRepo(db.session_factory, is_sqlite=True)

        async def fake_embed(text_val: str) -> list[float]:
            v = [0.0] * 384
            v[0] = 1.0 if "gradle" in text_val.lower() else 0.1
            v[1] = 1.0 - v[0]
            return v

        mem_repo._embed = fake_embed  # type: ignore[method-assign]
        await mem_repo.save_finding("office-app", "Gradle tip", "Use --no-daemon for CI", ("android",))
        await mem_repo.save_finding("office-app", "Unrelated", "Banana smoothie recipe", ("food",))
        hits = await mem_repo.hybrid_search("office-app", "gradle build", limit=2)
        assert hits
        assert hits[0].title == "Gradle tip"
        assert hits[0].score > hits[1].score
    finally:
        await db.shutdown()


def test_pna_cors_sqlite_ready_and_artifact_token_auth(tmp_path: Path) -> None:
    db_file = tmp_path / "api.db"
    cfg = Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        work_privacy_mode=True,
        api_token="secret-local-tok",
        auto_qualify_enabled=False,
    )
    app = create_app(cfg)
    with TestClient(app) as client:
        ready = client.get("/health/ready")
        assert ready.status_code == 200
        body = ready.json()
        assert body["status"] == "ready"
        assert body["backend"] == "sqlite"
        assert body["checkpointer"] is True

        preflight = client.options(
            "/api/workspaces",
            headers={
                "Origin": "https://aria.dirzaaulia.com",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Private-Network": "true",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers.get("access-control-allow-origin") == "https://aria.dirzaaulia.com"
        assert preflight.headers.get("access-control-allow-private-network") == "true"

        assert client.get("/api/workspaces?token=secret-local-tok").status_code == 401
        assert client.get("/api/conversations/missing/artifacts/screen.png").status_code == 401
        art_resp = client.get("/api/conversations/missing/artifacts/screen.png?token=secret-local-tok")
        assert art_resp.status_code == 404


def test_cli_local_env_and_pair_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ARIA_API_TOKEN", raising=False)
    env_file, token = ensure_local_env(tmp_path)
    assert env_file.exists()
    assert len(token) >= 20
    _, token2 = ensure_local_env(tmp_path)
    assert token2 == token
    pair = build_pair_url("https://aria.dirzaaulia.com/", 8765, token)
    assert pair == f"https://aria.dirzaaulia.com/#local=http://127.0.0.1:8765&token={token}"
