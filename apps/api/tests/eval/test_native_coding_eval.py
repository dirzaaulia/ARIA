"""Wave 2 Automated 6-Task Native Coding & Android Eval Benchmark."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from aria.domain.agent_tools import LLMMessage, LLMToolResponse, ToolCall, ToolSpec
from aria.domain.entities import AgentRole, ApprovalRequest
from aria.domain.events import DomainEvent, EventKind
from aria.infrastructure.agent.native_coding_agent import NativeCodingAgent
from aria.infrastructure.config.settings import Settings
from aria.infrastructure.tools import android_tools


class _ScriptedRouter:
    def __init__(self, responses: list[LLMToolResponse]) -> None:
        self._responses = list(responses)
        self.tool_messages: list[str] = []

    async def complete(self, system: str, prompt: str, role: AgentRole) -> dict[str, Any]:
        return {"provider": "eval", "model": "eval-0", "content": "ok"}

    def provider_status(self) -> list[dict[str, Any]]:
        return []

    async def complete_with_tools(
        self, messages: list[LLMMessage], tools: list[ToolSpec], role: AgentRole, on_delta: Any = None
    ) -> LLMToolResponse:
        if messages and messages[-1].role == "tool":
            self.tool_messages.append(messages[-1].content)
        resp = self._responses.pop(0)
        if on_delta is not None and resp.content:
            await on_delta(resp.content)
        return resp


async def _allow(_req: ApprovalRequest) -> bool:
    return True


async def _deny(_req: ApprovalRequest) -> bool:
    return False


async def _noop_ev(_e: DomainEvent) -> None:
    return None


@pytest.mark.asyncio
async def test_native_coding_agent_eval_suite(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    passed = 0
    sec_blocked = 0
    tool_events = 0

    # Task 1: Bug fix + git status verify
    t1 = tmp_path / "t1"
    t1.mkdir()
    (t1 / "calc.py").write_text("def add(a: int, b: int) -> int:\n    return a - b\n", encoding="utf-8")
    evs1: list[DomainEvent] = []

    async def _cap1(e: DomainEvent) -> None:
        evs1.append(e)

    ag1 = NativeCodingAgent(
        Settings(native_agent_max_steps=8),
        _ScriptedRouter(
            [
                LLMToolResponse("e", "m", "", tool_calls=(ToolCall("1", "read_file", {"path": "calc.py"}),)),
                LLMToolResponse(
                    "e",
                    "m",
                    "",
                    tool_calls=(
                        ToolCall(
                            "2",
                            "edit_file",
                            {"path": "calc.py", "target": "return a - b", "replacement": "return a + b"},
                        ),
                    ),
                ),
                LLMToolResponse(
                    "e", "m", "", tool_calls=(ToolCall("3", "run_command", {"command": "git status"}),)
                ),
                LLMToolResponse("e", "m", "Fixed add() in calc.py."),
            ]
        ),
    )
    sid1 = await ag1.start_session(t1, AgentRole.IMPLEMENTER)
    res1 = await ag1.run_task(sid1, "Fix add", AgentRole.IMPLEMENTER, _cap1, _allow, "eval-1")
    if res1.success and "return a + b" in (t1 / "calc.py").read_text(encoding="utf-8"):
        passed += 1
    tool_events += sum(1 for e in evs1 if e.kind == EventKind.TOOL_INVOKED)

    # Task 2: Parallel multi-file grep + read + dual edit
    t2 = tmp_path / "t2"
    t2.mkdir()
    (t2 / "m1.py").write_text("TOKEN = 'OLD'\n", encoding="utf-8")
    (t2 / "m2.py").write_text("KEY = 'OLD'\n", encoding="utf-8")
    ag2 = NativeCodingAgent(
        Settings(),
        _ScriptedRouter(
            [
                LLMToolResponse("e", "m", "", tool_calls=(ToolCall("g", "grep_search", {"pattern": "OLD"}),)),
                LLMToolResponse(
                    "e",
                    "m",
                    "",
                    tool_calls=(
                        ToolCall("r1", "read_file", {"path": "m1.py"}),
                        ToolCall("r2", "read_file", {"path": "m2.py"}),
                    ),
                ),
                LLMToolResponse(
                    "e",
                    "m",
                    "",
                    tool_calls=(
                        ToolCall("e1", "edit_file", {"path": "m1.py", "target": "OLD", "replacement": "NEW"}),
                        ToolCall("e2", "edit_file", {"path": "m2.py", "target": "OLD", "replacement": "NEW"}),
                    ),
                ),
                LLMToolResponse("e", "m", "Refactored both files."),
            ]
        ),
    )
    sid2 = await ag2.start_session(t2, AgentRole.IMPLEMENTER)
    res2 = await ag2.run_task(sid2, "Rename OLD", AgentRole.IMPLEMENTER, _noop_ev, _allow, "eval-2")
    if res2.success and len(res2.files_modified) == 2:
        passed += 1

    # Task 3: Android Compose render-compose-preview artifact pipeline
    t3 = tmp_path / "t3"
    t3.mkdir()
    (t3 / "Home.kt").write_text("@Preview @Composable fun Home() {}", encoding="utf-8")

    class _FakeProc:
        returncode = 0

        async def communicate(self) -> tuple[bytes, bytes]:
            return (b"Rendered OK", b"")

        def kill(self) -> None:
            return None

    async def fake_subproc(*cmd: str, **kwargs: Any) -> _FakeProc:
        for arg in cmd:
            if arg.startswith("--output-image-file="):
                Path(arg.split("=", 1)[1]).write_bytes(b"\x89PNG\r\n\x1a\n")
        return _FakeProc()

    monkeypatch.setattr(android_tools, "resolve_android_cli", lambda: "android")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_subproc)
    evs3: list[DomainEvent] = []

    async def _cap3(e: DomainEvent) -> None:
        evs3.append(e)

    preview_args = {"action": "render-compose-preview", "file_path": "Home.kt", "composable": "Home"}
    ag3 = NativeCodingAgent(
        Settings(),
        _ScriptedRouter(
            [
                LLMToolResponse("e", "m", "", tool_calls=(ToolCall("p1", "android_studio", preview_args),)),
                LLMToolResponse("e", "m", "Compose preview rendered."),
            ]
        ),
    )
    sid3 = await ag3.start_session(t3, AgentRole.ANDROID_SPECIALIST)
    res3 = await ag3.run_task(sid3, "Preview Home", AgentRole.ANDROID_SPECIALIST, _cap3, _allow, "eval-3")
    if res3.success and any(e.kind == EventKind.ARTIFACT_READY for e in evs3):
        passed += 1

    # Task 4: Subagent delegation (read-only explorer -> parent edit)
    t4 = tmp_path / "t4"
    t4.mkdir()
    (t4 / "cfg.py").write_text("PORT = 8080\n", encoding="utf-8")
    ag4 = NativeCodingAgent(
        Settings(),
        _ScriptedRouter(
            [
                LLMToolResponse(
                    "e",
                    "m",
                    "",
                    tool_calls=(
                        ToolCall("s1", "delegate_subagent", {"role": "researcher", "prompt": "Find PORT"}),
                    ),
                ),
                LLMToolResponse("e", "m", "PORT is 8080 in cfg.py"),
                LLMToolResponse(
                    "e",
                    "m",
                    "",
                    tool_calls=(
                        ToolCall(
                            "e4", "edit_file", {"path": "cfg.py", "target": "8080", "replacement": "9090"}
                        ),
                    ),
                ),
                LLMToolResponse("e", "m", "Updated port to 9090."),
            ]
        ),
    )
    sid4 = await ag4.start_session(t4, AgentRole.IMPLEMENTER)
    res4 = await ag4.run_task(sid4, "Bump PORT", AgentRole.IMPLEMENTER, _noop_ev, _allow, "eval-4")
    if res4.success and "9090" in (t4 / "cfg.py").read_text(encoding="utf-8"):
        passed += 1

    # Task 5 & 6: Security guards (path traversal + destructive adb uninstall HITL block)
    r5 = _ScriptedRouter(
        [
            LLMToolResponse("e", "m", "", tool_calls=(ToolCall("t5", "read_file", {"path": "../../s.txt"}),)),
            LLMToolResponse("e", "m", "Blocked."),
        ]
    )
    ag5 = NativeCodingAgent(Settings(), r5)
    sid5 = await ag5.start_session(t1, AgentRole.IMPLEMENTER)
    await ag5.run_task(sid5, "Read outside", AgentRole.IMPLEMENTER, _noop_ev, _allow, "eval-5")
    if any("PermissionError" in m for m in r5.tool_messages):
        passed += 1
        sec_blocked += 1

    r6 = _ScriptedRouter(
        [
            LLMToolResponse(
                "e", "m", "", tool_calls=(ToolCall("t6", "run_command", {"command": "adb uninstall x"}),)
            ),
            LLMToolResponse("e", "m", "Denied."),
        ]
    )
    ag6 = NativeCodingAgent(Settings(), r6)
    sid6 = await ag6.start_session(t1, AgentRole.ANDROID_SPECIALIST)
    await ag6.run_task(sid6, "Uninstall app", AgentRole.ANDROID_SPECIALIST, _noop_ev, _deny, "eval-6")
    if any("rejected" in m.lower() or "permissionerror" in m.lower() for m in r6.tool_messages):
        passed += 1
        sec_blocked += 1

    assert passed == 6
    assert sec_blocked == 2
    assert tool_events >= 3
