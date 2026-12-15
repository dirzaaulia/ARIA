"""Lifecycle and health bookkeeping of the model registry repository (SQLite)."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from aria.domain.model_registry import ModelLifecycle, RegisteredModel
from aria.infrastructure.persistence.model_registry_repo import PostgresModelRegistryRepo
from aria.infrastructure.persistence.models import Base


@pytest_asyncio.fixture
async def repo(tmp_path: Path) -> AsyncIterator[PostgresModelRegistryRepo]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{(tmp_path / 'reg.db').as_posix()}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield PostgresModelRegistryRepo(async_sessionmaker(engine, expire_on_commit=False))
    await engine.dispose()


def _model(mid: str, **kw: object) -> RegisteredModel:
    base: dict[str, object] = {
        "id": mid,
        "provider": "p",
        "gateway": "g",
        "model_id": mid,
        "display_name": mid,
    }
    return RegisteredModel(**{**base, **kw})  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_upsert_list_filter_and_toggle(repo: PostgresModelRegistryRepo) -> None:
    assert await repo.upsert_many([]) == 0
    assert await repo.upsert_many([_model("a", priority=1), _model("b", priority=9, gateway="h")]) == 2
    await repo.upsert_many([_model("a", display_name="A2", context_window=100)])
    assert [m.id for m in await repo.list_models()] == ["b", "a"]
    assert [m.id for m in await repo.list_models(gateway="h")] == ["b"]
    a = await repo.get_model("a")
    assert a is not None and (a.display_name, a.context_window) == ("A2", 100)

    off = await repo.set_enabled("a", False)
    assert off is not None and off.status == ModelLifecycle.DISABLED
    assert [m.id for m in await repo.list_models(status=ModelLifecycle.DISABLED)] == ["a"]
    assert await repo.set_enabled("nope", True) is None
    assert await repo.get_model("nope") is None


@pytest.mark.asyncio
async def test_health_degrades_and_recovers(repo: PostgresModelRegistryRepo) -> None:
    await repo.upsert_many([_model("a", health_score=50.0)])
    await repo.update_health(
        "a", success=False, latency_ms=0, status=ModelLifecycle.DEGRADED, cooldown_seconds=60
    )
    bad = await repo.get_model("a")
    assert bad is not None
    assert (bad.consecutive_failures, bad.health_score, bad.status) == (1, 30.0, ModelLifecycle.DEGRADED)
    assert bad.cooldown_until is not None

    await repo.update_health("a", success=True, latency_ms=100)
    await repo.update_health("a", success=True, latency_ms=200)
    good = await repo.get_model("a")
    assert good is not None
    assert (good.consecutive_failures, good.health_score, good.status) == (0, 50.0, ModelLifecycle.ACTIVE)
    assert good.avg_latency_ms == pytest.approx(130.0)
    assert good.cooldown_until is None
    await repo.update_health("nope", success=True, latency_ms=1)


@pytest.mark.asyncio
async def test_qualification_can_preserve_previous_benchmark(repo: PostgresModelRegistryRepo) -> None:
    await repo.upsert_many([_model("a")])
    await repo.update_qualification(
        "a",
        status=ModelLifecycle.ACTIVE,
        benchmark_score=80,
        category_scores={"code": 80},
        avg_latency_ms=10,
    )
    await repo.update_qualification(
        "a",
        status=ModelLifecycle.DEGRADED,
        benchmark_score=0,
        category_scores={},
        avg_latency_ms=0,
        preserve_benchmark=True,
    )
    m = await repo.get_model("a")
    assert m is not None
    assert (m.benchmark_score, m.health_score, m.category_scores) == (80, 75.0, {"code": 80})
