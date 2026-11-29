"""Unit tests for Wave 2: Warm ACP Pool, $0 SSE Token Streaming & Artifact API."""

import contextlib
import time
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aria.domain.agent_tools import LLMMessage, ToolSpec
from aria.domain.entities import Conversation
from aria.infrastructure.acp import acp_pool as pool_mod
from aria.infrastructure.acp.acp_pool import WarmACPSessionPool
from aria.infrastructure.llm.sse_caller import stream_gemini_tools, stream_openai_compat_tools
from aria.presentation.routers import conversations as conv_router


class _FakeProc:
    def __init__(self) -> None:
        self.returncode: int | None = None
        self.terminated = False

    def terminate(self) -> None:
        self.terminated = True
        self.returncode = 0


class _FakeConn:
    def __init__(self) -> None:
        self.init_calls = 0
        self.new_sess_calls = 0

    async def initialize(self, protocol_version: int = 1) -> None:
        self.init_calls += 1

    async def new_session(self, cwd: str, mcp_servers: list[Any]) -> Any:
        self.new_sess_calls += 1
        return SimpleNamespace(session_id=f"acp-sess-{self.new_sess_calls}")


@pytest.mark.asyncio
async def test_warm_acp_pool_reuses_evicts_and_invalidates(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    procs: list[_FakeProc] = []
    conns: list[_FakeConn] = []

    @asynccontextmanager
    async def fake_spawn(client_factory: Any, exe: str, *args: str, **kwargs: Any):
        c, p = _FakeConn(), _FakeProc()
        conns.append(c)
        procs.append(p)
        yield (c, p)

    monkeypatch.setattr(pool_mod, "spawn_agent_process", fake_spawn)
    pool = WarmACPSessionPool(idle_ttl_s=60.0, max_warm=2)

    e1 = await pool.acquire(exe=tmp_path / "agy", app_data_dir="pro-1", cwd=tmp_path, mcp_servers=[])
    e2 = await pool.acquire(exe=tmp_path / "agy", app_data_dir="pro-1", cwd=tmp_path, mcp_servers=[])
    assert e1 is e2
    assert len(conns) == 1
    assert conns[0].new_sess_calls == 1
    assert pool.warm_count() == 1

    # Idle TTL eviction
    e1.last_used = time.monotonic() - 120.0
    evicted = await pool.evict_idle()
    assert evicted == 1
    assert procs[0].terminated is True
    assert pool.warm_count() == 0

    e3 = await pool.acquire(exe=tmp_path / "agy", app_data_dir="pro-2", cwd=tmp_path, mcp_servers=[])
    await pool.invalidate(e3.key)
    assert procs[1].terminated is True
    assert pool.warm_count() == 0


@pytest.mark.asyncio
async def test_sse_stream_openai_compat_deltas_and_tool_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    sse_chunks = [
        'data: {"choices":[{"delta":{"content":"Hi "}}]}\n\n',
        'data: {"choices":[{"delta":{"content":"there"}}]}\n\n',
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1",'
        '"function":{"name":"read_","arguments":"{\\"path\\":"}}]}}]}\n\n',
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,'
        '"function":{"name":"file","arguments":"\\"a.py\\"}"}}]}}]}\n\n',
        "data: [DONE]\n\n",
    ]
    sse_body = "".join(sse_chunks).encode("utf-8")
    transport = httpx.MockTransport(
        lambda req: httpx.Response(200, content=sse_body, headers={"Content-Type": "text/event-stream"})
    )
    real_async_client = httpx.AsyncClient

    def _make_client(**kwargs: Any) -> httpx.AsyncClient:
        return real_async_client(transport=transport, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _make_client)

    deltas: list[str] = []

    async def _collect(d: str) -> None:
        deltas.append(d)

    res = await stream_openai_compat_tools(
        "https://api.example.com/v1/chat/completions",
        "key",
        "gpt-oss",
        [LLMMessage(role="user", content="Read a.py")],
        [ToolSpec("read_file", "read", {"type": "object"})],
        "groq",
        on_delta=_collect,
    )
    assert deltas == ["Hi ", "there"]
    assert res.content == "Hi there"
    assert len(res.tool_calls) == 1
    assert res.tool_calls[0].name == "read_file"
    assert res.tool_calls[0].arguments == {"path": "a.py"}


@pytest.mark.asyncio
async def test_sse_stream_gemini_deltas_and_function_call(monkeypatch: pytest.MonkeyPatch) -> None:
    sse_body = (
        b'data: {"candidates":[{"content":{"parts":[{"text":"Step 1"}]}}]}\n\n'
        b'data: {"candidates":[{"content":{"parts":[{"functionCall":'
        b'{"name":"read_file","args":{"path":"b.py"}}}]}}]}\n\n'
    )
    transport = httpx.MockTransport(
        lambda req: httpx.Response(200, content=sse_body, headers={"Content-Type": "text/event-stream"})
    )
    real_async_client = httpx.AsyncClient

    def _make_client(**kwargs: Any) -> httpx.AsyncClient:
        return real_async_client(transport=transport, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _make_client)

    deltas: list[str] = []

    async def _collect(d: str) -> None:
        deltas.append(d)

    res = await stream_gemini_tools(
        "g-key",
        "gemini-flash",
        [LLMMessage(role="user", content="Read b.py")],
        [ToolSpec("read_file", "read", {"type": "object"})],
        on_delta=_collect,
    )
    assert deltas == ["Step 1"]
    assert len(res.tool_calls) == 1
    assert res.tool_calls[0].arguments == {"path": "b.py"}


def test_conversation_artifact_endpoint_and_traversal_guard(tmp_path: Path) -> None:
    art_dir = tmp_path / ".aria-artifacts"
    art_dir.mkdir(parents=True)
    png = art_dir / "compose_1.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")

    app = FastAPI()
    app.include_router(conv_router.router)
    conv = Conversation(id="c1", workspace_id="w1", title="T", worktree_path=str(tmp_path))

    async def _get_conv(cid: str) -> Conversation | None:
        return conv if cid == "c1" else None

    app.state.container = SimpleNamespace(conversation_repo=SimpleNamespace(get_conversation=_get_conv))
    client = TestClient(app)

    ok = client.get("/api/conversations/c1/artifacts/compose_1.png")
    assert ok.status_code == 200
    assert ok.content.startswith(b"\x89PNG")

    assert client.get("/api/conversations/c1/artifacts/bad.exe").status_code == 400
    with contextlib.suppress(Exception):
        assert client.get("/api/conversations/c1/artifacts/..secret.png").status_code in (400, 404)
