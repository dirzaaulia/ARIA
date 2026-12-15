"""Wire-format tests for the $0 Gemini / OpenAI-compatible REST callers."""

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from aria.domain.agent_tools import LLMMessage, ToolCall, ToolSpec
from aria.infrastructure.llm import http_caller

Handler = Callable[[httpx.Request], httpx.Response]


def _mock_transport(monkeypatch: pytest.MonkeyPatch, handler: Handler) -> None:
    real_client = httpx.AsyncClient

    def factory(**kwargs: Any) -> httpx.AsyncClient:
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(http_caller.httpx, "AsyncClient", factory)


_TOOL = ToolSpec(name="read_file", description="Read", parameters={"type": "object"})
_HISTORY = [
    LLMMessage(role="system", content="sys"),
    LLMMessage(role="user", content="hi"),
    LLMMessage(role="assistant", content="", tool_calls=(ToolCall("c1", "read_file", {"p": "a"}),)),
    LLMMessage(role="tool", content="data", tool_call_id="c1", name="read_file"),
]


def test_parse_tool_args_variants() -> None:
    assert http_caller.parse_tool_args({"a": 1}) == {"a": 1}
    assert http_caller.parse_tool_args('{"a": 1}') == {"a": 1}
    assert http_caller.parse_tool_args("[1]") == {"raw": "[1]"}
    assert http_caller.parse_tool_args("{bad") == {"raw": "{bad"}
    assert http_caller.parse_tool_args(None) == {}


@pytest.mark.asyncio
async def test_openai_compat_text_sends_auth_and_reads_usage(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2},
            },
        )

    _mock_transport(monkeypatch, handler)
    out = await http_caller.call_openai_compat_rest("https://x.test/v1", "k", "m", "sys", "hi", "groq")
    assert (out["content"], out["tokens_in"], out["tokens_out"], out["provider"]) == ("ok", 3, 2, "groq")
    assert seen[0].headers["Authorization"] == "Bearer k"
    assert [m["role"] for m in json.loads(seen[0].content)["messages"]] == ["system", "user"]


@pytest.mark.asyncio
async def test_upstream_error_status_raises_for_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_transport(monkeypatch, lambda _req: httpx.Response(429, json={"error": "rate"}))
    with pytest.raises(httpx.HTTPStatusError):
        await http_caller.call_openai_compat_rest("https://x.test/v1", "", "m", "", "hi", "groq")


@pytest.mark.asyncio
async def test_openai_compat_tools_round_trip(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(json.loads(req.content))
        call = {"function": {"name": "read_file", "arguments": '{"p": "b"}'}}
        nameless = {"function": {"name": ""}}
        return httpx.Response(200, json={"choices": [{"message": {"tool_calls": [call, nameless]}}]})

    _mock_transport(monkeypatch, handler)
    res = await http_caller.call_openai_compat_tools("https://x.test/v1", "k", "m", _HISTORY, [_TOOL], "groq")
    assert [(c.name, c.arguments) for c in res.tool_calls] == [("read_file", {"p": "b"})]
    assert res.tool_calls[0].id.startswith("tc-")
    assert seen[0]["tool_choice"] == "auto"
    assert seen[0]["messages"][2]["tool_calls"][0]["id"] == "c1"
    assert seen[0]["messages"][3] == {"role": "tool", "tool_call_id": "c1", "content": "data"}


@pytest.mark.asyncio
async def test_gemini_text_and_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        parts = [{"text": "yo"}, {"functionCall": {"name": "read_file", "args": {"p": "c"}}}]
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": parts}}],
                "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 1},
            },
        )

    _mock_transport(monkeypatch, handler)
    text = await http_caller.call_gemini_rest("key", "g", "sys", "hi")
    assert (text["content"], text["tokens_in"]) == ("yo", 5)
    res = await http_caller.call_gemini_tools("key", "g", _HISTORY, [_TOOL])
    assert res.content == "yo"
    assert res.tool_calls[0].arguments == {"p": "c"}
    # API key travels in a header, never in the URL (URLs end up in logs).
    assert all("key" not in str(r.url) and r.headers["x-goog-api-key"] == "key" for r in seen)
    body = json.loads(seen[1].content)
    assert [c["role"] for c in body["contents"]] == ["user", "model", "user"]
    assert body["system_instruction"]["parts"][0]["text"] == "sys"
