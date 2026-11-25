"""Unit tests for pure domain policies (0 external deps, $0 deterministic)."""

from aria.domain.entities import ExecutionMode
from aria.domain.policies import SafetyPolicyEngine


def test_evaluate_command_blocks_destructive_root_rm() -> None:
    res = SafetyPolicyEngine.evaluate_command("rm -rf /")
    assert res.allowed is False
    assert res.risk_level == "critical"


def test_evaluate_command_flags_approval_for_git_push_and_del() -> None:
    push = SafetyPolicyEngine.evaluate_command("git push origin main")
    assert push.allowed is True
    assert push.requires_approval is True

    delete = SafetyPolicyEngine.evaluate_command("rm -f temp.txt")
    assert delete.allowed is True
    assert delete.requires_approval is True


def test_evaluate_command_allows_safe_checks() -> None:
    res = SafetyPolicyEngine.evaluate_command("git status --porcelain")
    assert res.allowed is True
    assert res.requires_approval is False


def test_classify_execution_mode() -> None:
    assert (
        SafetyPolicyEngine.classify_execution_mode("Explain this function", ExecutionMode.AUTO)
        == ExecutionMode.DIRECT
    )
    assert (
        SafetyPolicyEngine.classify_execution_mode(
            "Fix login state bug and add unit test", ExecutionMode.AUTO
        )
        == ExecutionMode.TEAM
    )
    assert (
        SafetyPolicyEngine.classify_execution_mode(
            "Refactor authentication module across all layers", ExecutionMode.AUTO
        )
        == ExecutionMode.MISSION
    )
    assert SafetyPolicyEngine.classify_execution_mode("Anything", ExecutionMode.TEAM) == ExecutionMode.TEAM
