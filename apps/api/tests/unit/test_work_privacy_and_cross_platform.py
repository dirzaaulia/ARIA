"""Unit tests for Work Privacy Mode, local Ollama routing, Git hygiene & macOS/Android parity."""

import subprocess
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aria.domain.entities import AgentRole
from aria.domain.model_registry import ModelLifecycle, ModelTrustTier, RegisteredModel
from aria.domain.work_privacy import WorkPrivacyConfig, is_gateway_allowed, is_local_database_url
from aria.infrastructure.android.stack_checks import detect_dir_stack
from aria.infrastructure.config.settings import Settings
from aria.infrastructure.git.worktree_manager import GitWorktreeManager
from aria.infrastructure.llm.discovery_engine import ModelDiscoveryEngine
from aria.infrastructure.llm.maintenance_worker import ModelMaintenanceWorker
from aria.infrastructure.llm.provider_catalog import GATEWAY_BY_ID
from aria.infrastructure.llm.qualification import ModelQualificationService
from aria.infrastructure.llm.router_helpers import build_text_candidates, rank_registry_models
from aria.presentation.routers import voice as voice_router


def test_local_database_url_guard() -> None:
    assert is_local_database_url("postgresql://aria:pw@127.0.0.1:5432/aria") is True
    assert is_local_database_url("postgresql://aria:pw@localhost:5433/aria") is True
    assert is_local_database_url("postgresql://aria:pw@[::1]:5433/aria") is True
    assert is_local_database_url("postgresql://aria:pw@10.20.30.40:5433/aria") is False
    assert is_local_database_url("postgresql://aria:pw@db.internal.company:5432/aria") is False


def test_gateway_allowlist_and_hard_blocks() -> None:
    cfg = WorkPrivacyConfig(
        enabled=True,
        allowed_providers=frozenset({"ollama", "groq", "llm7", "openrouter"}),
        allowed_models=frozenset({"qwen2.5-coder:14b", "groq:openai/gpt-oss-120b"}),
    )
    assert is_gateway_allowed(cfg, "ollama", "qwen2.5-coder:14b") is True
    assert is_gateway_allowed(cfg, "groq-free", "openai/gpt-oss-120b") is True
    assert is_gateway_allowed(cfg, "groq-free", "other-model") is False
    assert is_gateway_allowed(cfg, "llm7", "default") is False
    assert is_gateway_allowed(cfg, "kilo", "kilo-auto/free") is False
    assert is_gateway_allowed(cfg, "openrouter", "stealth/glyph-cluster", is_stealth=True) is False


def test_work_privacy_filters_router_candidates_and_prioritizes_ollama() -> None:
    settings = Settings(
        work_privacy_mode=True,
        ollama_base_url="http://127.0.0.1:11434/v1",
        ollama_models="qwen2.5-coder:7b",
        groq_api_key="gsk_test",
        gemini_api_key="AIzaTestKey",
        openrouter_api_key="sk-or-test",
        allow_untrusted_stealth_models=True,
    )
    privacy = settings.build_work_privacy_config()
    now = datetime.now(UTC)
    models = [
        RegisteredModel(
            id="gemini:gemini-3-flash-preview",
            provider="Google",
            gateway="gemini",
            model_id="gemini-3-flash-preview",
            display_name="Gemini Free",
            status=ModelLifecycle.ACTIVE,
            priority=90,
        ),
        RegisteredModel(
            id="llm7:default",
            provider="LLM7",
            gateway="llm7",
            model_id="default",
            display_name="LLM7",
            trust_tier=ModelTrustTier.UNTRUSTED_STEALTH,
            status=ModelLifecycle.ACTIVE,
            priority=95,
        ),
        RegisteredModel(
            id="groq:openai/gpt-oss-120b",
            provider="Groq",
            gateway="groq",
            model_id="openai/gpt-oss-120b",
            display_name="GPT OSS",
            status=ModelLifecycle.ACTIVE,
            priority=80,
        ),
    ]
    ranked = rank_registry_models(models, AgentRole.IMPLEMENTER, False, now, privacy=privacy)
    assert [m.gateway for m in ranked] == ["gemini", "groq", "llm7"]

    async def _gem(s: str, p: str, m: str) -> dict[str, object]:
        return {}

    async def _comp(u: str, k: str, m: str, s: str, p: str, g: str) -> dict[str, object]:
        return {}

    cands = build_text_candidates(
        models=ranked,
        settings=settings,
        has_private=False,
        system="sys",
        prompt="hi",
        call_gemini=_gem,
        call_compat=_comp,
        privacy=privacy,
    )
    keys = [c[0] for c in cands]
    assert "ollama:qwen2.5-coder:7b" in keys
    assert any(k.startswith("gemini") for k in keys)
    assert any(k.startswith("groq") for k in keys)


@pytest.mark.asyncio
async def test_maintenance_worker_skips_in_work_mode() -> None:
    settings = Settings(work_privacy_mode=True)
    fake_reg = SimpleNamespace()
    worker = ModelMaintenanceWorker(
        settings,
        ModelDiscoveryEngine(settings, registry=fake_reg),  # type: ignore[arg-type]
        ModelQualificationService(settings, registry=fake_reg),  # type: ignore[arg-type]
        fake_reg,  # type: ignore[arg-type]
    )
    worker.start()
    assert worker.is_running is False
    res = await worker.run_once()
    assert res["skipped"] == "work_privacy_mode"
    assert res["probed"] == 0


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, check=True)
    return proc.stdout.strip()


def test_worktree_uses_git_info_exclude_and_guards_protected_branch(tmp_path: Path) -> None:
    repo = tmp_path / "office-repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "dev@example.com")
    (repo / "app.kt").write_text("fun main() = Unit\n", encoding="utf-8")
    _git(repo, "add", "app.kt")
    _git(repo, "commit", "-m", "initial")

    mgr = GitWorktreeManager(protected_branches=frozenset({"main", "master"}))
    sess = mgr.create_worktree("m-work-1", "ws-1", repo)
    assert not (repo / ".gitignore").exists()
    exclude_txt = (repo / ".git" / "info" / "exclude").read_text(encoding="utf-8")
    assert ".aria-worktrees/" in exclude_txt
    assert ".aria-artifacts/" in exclude_txt

    # Changes + preview artifact inside worktree
    (sess.worktree_path / "app.kt").write_text("fun main() = println(1)\n", encoding="utf-8")
    art = sess.worktree_path / ".aria-artifacts"
    art.mkdir()
    (art / "compose_1.png").write_bytes(b"PNG")

    # Blocked when checked out on protected 'main'
    blocked = mgr.merge_worktree(sess, "aria work")
    assert blocked["merged"] is False
    assert "protected branch 'main'" in blocked["error"]
    assert sess.worktree_path.exists()

    # Allowed on feature branch, and .aria-artifacts never committed
    _git(repo, "checkout", "-b", "feat/task-1")
    ok = mgr.merge_worktree(sess, "feat: update app")
    assert ok["merged"] is True
    diff_out = _git(repo, "diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD^1", "HEAD")
    committed_files = diff_out.splitlines()
    tree_files = _git(repo, "ls-tree", "-r", "--name-only", "HEAD").splitlines()
    assert "app.kt" in committed_files
    assert not any(".aria-artifacts" in f for f in tree_files)
    assert "println(1)" in (repo / "app.kt").read_text(encoding="utf-8")


def test_groovy_gradle_detection_and_voice_blocked_in_work_mode(tmp_path: Path) -> None:
    groovy_dir = tmp_path / "legacy-android"
    groovy_dir.mkdir()
    (groovy_dir / "build.gradle").write_text("plugins { id 'com.android.application' }", encoding="utf-8")
    assert detect_dir_stack(groovy_dir) == "android-kmp"

    app = FastAPI()
    app.include_router(voice_router.router)
    app.state.container = SimpleNamespace(settings=Settings(work_privacy_mode=True))
    client = TestClient(app)
    resp = client.post("/api/voice/synthesize", json={"text": "hello world"})
    assert resp.status_code == 403
    assert "ollama" in GATEWAY_BY_ID


def test_untrusted_stealth_gateways_are_opt_in() -> None:
    default = WorkPrivacyConfig()
    assert is_gateway_allowed(default, "llm7", "default", is_stealth=True) is False
    assert is_gateway_allowed(default, "groq", "openai/gpt-oss-120b") is True
    opted_in = WorkPrivacyConfig(allow_untrusted_stealth=True)
    assert is_gateway_allowed(opted_in, "llm7", "default", is_stealth=True) is True
    assert Settings().build_work_privacy_config().allow_untrusted_stealth is False
