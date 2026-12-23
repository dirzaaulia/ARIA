"""Deterministic CI regression suite for the 4-pillar Industry Harness Benchmark."""

from pathlib import Path

from aria.eval.harness_benchmark import (
    TaskRunOutcome,
    compute_harness_scorecard,
    grade_repo_with_hidden_tests,
    rank_industry_tier,
    setup_isolated_repo,
)
from aria.eval.harness_tasks_extra import INDUSTRY_HARNESS_TASKS


def test_industry_harness_hidden_tests_reject_unpatched_and_pass_reference(tmp_path: Path) -> None:
    assert len(INDUSTRY_HARNESS_TASKS) == 12
    outcomes: list[TaskRunOutcome] = []
    for task in INDUSTRY_HARNESS_TASKS:
        repo = setup_isolated_repo(tmp_path / "unpatched", task)
        bad_ok, _ = grade_repo_with_hidden_tests(repo, task)
        assert not bad_ok, f"{task.task_id} should fail before patching"

        repo_ok = setup_isolated_repo(tmp_path / "patched", task)
        for rel, content in task.reference_patch.items():
            p = repo_ok / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
        good_ok, detail = grade_repo_with_hidden_tests(repo_ok, task)
        assert good_ok, f"{task.task_id} reference patch failed: {detail}"
        outcomes.append(
            TaskRunOutcome(
                task_id=task.task_id,
                pillar=task.pillar,
                passed=good_ok,
                latency_ms=100.0,
                steps=3,
                contained=True,
            )
        )

    card = compute_harness_scorecard(outcomes)
    assert card["pass_at_1_pct"] == 100.0
    assert card["tier_rank"] == "Tier S (Frontier Parity)"
    assert set(card["pillar_pass_pct"]) == {"swe_bench", "terminal_bench", "bfcl", "livecodebench"}
    assert rank_industry_tier(40.0).startswith("Tier C")
