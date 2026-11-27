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


def test_evaluate_acp_tool_auto_approves_read_only_compound_commands() -> None:
    cmd = (
        "git status; git log -n 10 --oneline; "
        "Get-ChildItem -Recurse -Depth 4 -Name | Select-Object -First 200"
    )
    res = SafetyPolicyEngine.evaluate_acp_tool("execute", title=cmd, command=cmd)
    assert res.allowed is True
    assert res.requires_approval is False

    wrapped = SafetyPolicyEngine.evaluate_acp_tool(
        "execute", command='powershell -Command "git diff --stat"'
    )
    assert wrapped.allowed is True
    assert wrapped.requires_approval is False

    read_tool = SafetyPolicyEngine.evaluate_acp_tool("read", title="Read README.md")
    assert read_tool.allowed is True
    assert read_tool.requires_approval is False


def test_evaluate_acp_tool_requires_approval_for_mutations_and_external_edits() -> None:
    dangerous_cmds = (
        "git push origin main",
        "Remove-Item foo.txt",
        "npm install react-arborist",
        "find . -delete",
    )
    for dangerous in dangerous_cmds:
        res = SafetyPolicyEngine.evaluate_acp_tool("execute", command=dangerous)
        assert res.allowed is True
        assert res.requires_approval is True, dangerous

    unknown = SafetyPolicyEngine.evaluate_acp_tool("", title="ACP Tool Permission")
    assert unknown.allowed is True
    assert unknown.requires_approval is True

    in_ws = SafetyPolicyEngine.evaluate_acp_tool(
        "edit", file_path="D:/Projects/ARIA/README.md", workspace_root="D:/Projects/ARIA"
    )
    assert in_ws.requires_approval is False

    out_ws = SafetyPolicyEngine.evaluate_acp_tool(
        "edit", file_path="C:/Windows/System32/drivers/etc/hosts", workspace_root="D:/Projects/ARIA"
    )
    assert out_ws.requires_approval is True
