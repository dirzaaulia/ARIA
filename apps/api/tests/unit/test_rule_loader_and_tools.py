"""Tests for always-on rule_loader, ask_user clarification gate, and SSRF-safe web_tools."""

from pathlib import Path

import pytest

from aria.domain.agent_tools import ToolCall
from aria.domain.entities import AgentRole, ApprovalRequest
from aria.domain.events import DomainEvent
from aria.infrastructure.agent.prompts import build_system_prompt
from aria.infrastructure.agent.rule_loader import load_workspace_rules_block
from aria.infrastructure.tools.tool_registry import ToolBelt
from aria.infrastructure.tools.web_tools import assert_public_url


def test_rule_loader_pins_agents_openspec_and_matching_skill(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_text("NEVER use fake data. Keep files < 250 lines.", encoding="utf-8")
    spec_dir = tmp_path / ".openspec" / "specs"
    spec_dir.mkdir(parents=True)
    (spec_dir / "01-arch.md").write_text("domain/ is 100% pure Python.", encoding="utf-8")
    skill_dir = tmp_path / ".agents" / "skills" / "cloudflare-dns"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "Use Full (strict) SSL for proxied Cloudflare records.", encoding="utf-8"
    )

    block = load_workspace_rules_block(tmp_path, "Please configure cloudflare dns record")
    assert "Pinned Workspace Rules & Specs" in block
    assert "NEVER use fake data" in block
    assert "domain/ is 100% pure Python" in block
    assert "Full (strict)" in block

    sys_prompt = build_system_prompt(AgentRole.IMPLEMENTER, tmp_path, "cloudflare dns")
    assert "Non-Negotiable Engineering & Honesty Rules" in sys_prompt
    assert "ask_user" in sys_prompt


def test_web_tools_blocks_ssrf_loopback_and_private_ips() -> None:
    for bad in ("http://127.0.0.1:8765/", "http://localhost:3000", "file:///etc/passwd"):
        with pytest.raises((PermissionError, ValueError)):
            assert_public_url(bad)


@pytest.mark.asyncio
async def test_toolbelt_ask_user_and_strict_offline_disables_web(tmp_path: Path) -> None:
    events: list[DomainEvent] = []
    asked: list[ApprovalRequest] = []

    async def _on_event(ev: DomainEvent) -> None:
        events.append(ev)

    async def _on_perm(req: ApprovalRequest) -> bool:
        asked.append(req)
        return False

    belt = ToolBelt(
        cwd=tmp_path,
        role=AgentRole.IMPLEMENTER,
        mission_id="m-1",
        on_event=_on_event,
        on_permission=_on_perm,
        allow_web_tools=False,
    )
    names = {s.name for s in belt.specs()}
    assert "ask_user" in names
    assert "web_fetch" not in names
    assert "web_search" not in names

    res = await belt.execute(
        ToolCall(
            id="tc-1",
            name="ask_user",
            arguments={"question": "Missing API key", "reason": "No fake data allowed"},
        )
    )
    assert not res.is_error
    assert "declined or cancelled" in res.output
    assert len(asked) == 1
    assert asked[0].action_type == "ask_user"
    assert asked[0].details.get("question") == "Missing API key"
