"""Rate-limited background auto-discovery & 3-probe qualification worker for $0 LLMs."""

import asyncio
import contextlib
import logging
from datetime import UTC, datetime
from typing import Any

from aria.domain.model_registry import ModelLifecycle, RegisteredModel
from aria.domain.ports import ModelRegistryPort
from aria.infrastructure.config.settings import Settings
from aria.infrastructure.llm.discovery_engine import ModelDiscoveryEngine
from aria.infrastructure.llm.provider_catalog import GATEWAY_BY_ID, resolve_gateway_key
from aria.infrastructure.llm.qualification import ModelQualificationService

logger = logging.getLogger("aria.llm_maintenance")


def _candidate_sort_key(m: RegisteredModel) -> tuple[int, int, int, str]:
    spec = GATEWAY_BY_ID.get(m.gateway)
    tier_rank = 0 if (spec is not None and spec.tier in {"A", "C"}) else 1
    hf_rank = 0 if "hf_top" in m.capabilities else 1
    return (tier_rank, hf_rank, -m.priority, m.id)


class ModelMaintenanceWorker:
    """Periodically qualifies unverified/degraded $0 models without burning free quotas."""

    def __init__(
        self,
        settings: Settings,
        discovery: ModelDiscoveryEngine,
        qualifier: ModelQualificationService,
        registry: ModelRegistryPort,
        batch_delay_s: float = 2.0,
        startup_delay_s: float = 15.0,
    ) -> None:
        self._settings = settings
        self._discovery = discovery
        self._qualifier = qualifier
        self._registry = registry
        self._batch_delay_s = batch_delay_s
        self._startup_delay_s = startup_delay_s
        self._task: asyncio.Task[None] | None = None
        self._stopping = False

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self) -> None:
        if (
            self._settings.work_privacy_mode
            or not self._settings.auto_qualify_enabled
            or self._task is not None
        ):
            return
        self._stopping = False
        self._task = asyncio.create_task(self._loop(), name="aria-model-maintenance")

    async def stop(self) -> None:
        self._stopping = True
        if self._task is None:
            return
        self._task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._task
        self._task = None

    def _can_probe(self, m: RegisteredModel, now: datetime) -> bool:
        spec = GATEWAY_BY_ID.get(m.gateway)
        if spec is None:
            return False
        if not resolve_gateway_key(spec, self._settings) and not spec.allows_anonymous_chat:
            return False
        if m.status in (ModelLifecycle.DISCOVERED, ModelLifecycle.UNVERIFIED, ModelLifecycle.RECHECK):
            return True
        if m.status == ModelLifecycle.DEGRADED:
            return m.cooldown_until is None or m.cooldown_until <= now
        return False

    async def run_once(self) -> dict[str, Any]:
        if self._settings.work_privacy_mode:
            return {
                "discovered": 0,
                "probed": 0,
                "promoted_active": 0,
                "results": [],
                "skipped": "work_privacy_mode",
            }
        models = await self._registry.list_models()
        discovered_count = 0
        if not models:
            disc = await self._discovery.discover_all()
            discovered_count = int(disc.get("discovered_total", 0))
            models = await self._registry.list_models()

        now = datetime.now(UTC)
        eligible = [m for m in models if self._can_probe(m, now)]
        eligible.sort(key=_candidate_sort_key)
        batch = eligible[: max(1, self._settings.auto_qualify_batch_size)]
        results: list[dict[str, Any]] = []
        for idx, candidate in enumerate(batch):
            if self._stopping:
                break
            try:
                res = await self._qualifier.qualify_model(candidate.id)
                results.append(res)
            except Exception as exc:
                logger.debug("Auto-qualify skipped %s: %s", candidate.id, exc)
            if idx + 1 < len(batch) and self._batch_delay_s > 0:
                await asyncio.sleep(self._batch_delay_s)

        active_after = len([r for r in results if r.get("status") == ModelLifecycle.ACTIVE.value])
        return {
            "discovered": discovered_count,
            "probed": len(results),
            "promoted_active": active_after,
            "results": results,
        }

    async def _loop(self) -> None:
        try:
            if self._startup_delay_s > 0:
                await asyncio.sleep(self._startup_delay_s)
            while not self._stopping:
                try:
                    summary = await self.run_once()
                    logger.info(
                        "Auto-qualifier cycle complete: probed=%s active=%s",
                        summary["probed"],
                        summary["promoted_active"],
                    )
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Auto-qualifier cycle error: %s", exc)
                await asyncio.sleep(max(60, self._settings.auto_qualify_interval_s))
        except asyncio.CancelledError:
            return
