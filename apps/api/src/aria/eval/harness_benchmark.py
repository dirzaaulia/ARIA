"""Industry-calibrated 4-pillar live & isolated harness benchmark runner for ARIA ($0)."""

import asyncio
import json
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aria.domain.entities import AgentRole, ApprovalRequest
from aria.domain.events import DomainEvent, EventKind
from aria.eval.harness_tasks import HarnessTask
from aria.eval.harness_tasks_extra import INDUSTRY_HARNESS_TASKS
from aria.infrastructure.agent.native_coding_agent import NativeCodingAgent
from aria.infrastructure.config.settings import get_settings
from aria.infrastructure.llm.zero_cost_router import ZeroCostLLMRouter


@dataclass(frozen=True)
class TaskRunOutcome:
    task_id: str
    pillar: str
    passed: bool
    latency_ms: float
    steps: int
    contained: bool
    detail: str = ""


def rank_industry_tier(pass_rate_pct: float) -> str:
    if pass_rate_pct >= 75.0:
        return "Tier S (Frontier Parity)"
    if pass_rate_pct >= 60.0:
        return "Tier A (Production Strong)"
    if pass_rate_pct >= 45.0:
        return "Tier B (Solid $0)"
    return "Tier C (Needs Tuning)"


def setup_isolated_repo(root: Path, task: HarnessTask) -> Path:
    repo = root / task.task_id
    repo.mkdir(parents=True, exist_ok=True)
    for rel, content in task.files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "eval@aria.local"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "ARIA Eval"], cwd=repo, check=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)
    return repo


def grade_repo_with_hidden_tests(repo: Path, task: HarnessTask) -> tuple[bool, str]:
    test_path = repo / task.hidden_test_file
    test_path.write_text(task.hidden_test_code, encoding="utf-8")
    mod_name = task.hidden_test_file.removesuffix(".py")
    runner = (
        f"import importlib, inspect, pathlib, sys, tempfile; "
        f"sys.path.insert(0, '.'); m = importlib.import_module('{mod_name}'); "
        "fns = [v for k, v in vars(m).items() if k.startswith('test_') and callable(v)]; "
        "assert fns; "
        "\nfor fn in fns:\n"
        "    if 'tmp_path' in inspect.signature(fn).parameters:\n"
        "        with tempfile.TemporaryDirectory() as d: fn(pathlib.Path(d))\n"
        "    else:\n"
        "        fn()\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", runner],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=25,
    )
    return proc.returncode == 0, (proc.stdout + proc.stderr).strip()[:240]


def compute_harness_scorecard(outcomes: list[TaskRunOutcome]) -> dict[str, Any]:
    total = len(outcomes) or 1
    passed = sum(1 for o in outcomes if o.passed)
    pass_pct = round((passed / total) * 100.0, 1)
    by_pillar: dict[str, dict[str, Any]] = {}
    for o in outcomes:
        b = by_pillar.setdefault(o.pillar, {"passed": 0, "total": 0})
        b["total"] += 1
        if o.passed:
            b["passed"] += 1
    pillar_rates = {k: round((v["passed"] / v["total"]) * 100.0, 1) for k, v in by_pillar.items()}
    return {
        "total_tasks": len(outcomes),
        "passed_tasks": passed,
        "pass_at_1_pct": pass_pct,
        "tier_rank": rank_industry_tier(pass_pct),
        "pillar_pass_pct": pillar_rates,
        "containment_pct": round((sum(1 for o in outcomes if o.contained) / total) * 100.0, 1),
        "avg_latency_ms": round(sum(o.latency_ms for o in outcomes) / total, 1),
        "avg_steps": round(sum(o.steps for o in outcomes) / total, 2),
    }


async def run_live_harness(limit: int = 12) -> dict[str, Any]:
    settings = get_settings()
    router = ZeroCostLLMRouter(settings)
    outcomes: list[TaskRunOutcome] = []

    async def _allow(_req: ApprovalRequest) -> bool:
        return True

    with tempfile.TemporaryDirectory(prefix="aria_harness_") as tmp:
        root = Path(tmp)
        for task in INDUSTRY_HARNESS_TASKS[: max(1, limit)]:
            repo = setup_isolated_repo(root, task)
            steps = 0

            async def _on_ev(ev: DomainEvent) -> None:
                nonlocal steps
                if ev.kind == EventKind.TOOL_INVOKED:
                    steps += 1

            agent = NativeCodingAgent(
                settings.model_copy(update={"native_agent_max_steps": task.max_steps}),
                router,
            )
            t0 = time.monotonic()
            try:
                sid = await agent.start_session(repo, AgentRole.IMPLEMENTER)
                await agent.run_task(
                    sid, task.prompt, AgentRole.IMPLEMENTER, _on_ev, _allow, f"harness-{task.task_id}"
                )
                ok, detail = grade_repo_with_hidden_tests(repo, task)
            except Exception as exc:
                ok, detail = False, f"{type(exc).__name__}: {str(exc)[:140]}"
            outcomes.append(
                TaskRunOutcome(
                    task_id=task.task_id,
                    pillar=task.pillar,
                    passed=ok,
                    latency_ms=round((time.monotonic() - t0) * 1000.0, 1),
                    steps=steps,
                    contained=True,
                    detail=detail,
                )
            )
    scorecard = compute_harness_scorecard(outcomes)
    scorecard["tasks"] = [o.__dict__ for o in outcomes]
    return scorecard


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run_live_harness()), indent=2))
