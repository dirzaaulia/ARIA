"""Token-by-token SSE streaming tool-calling clients for $0 Gemini & OpenAI-compat APIs."""

import contextlib
import json
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from aria.domain.agent_tools import LLMMessage, LLMToolResponse, ToolCall, ToolSpec
from aria.infrastructure.llm.http_caller import parse_tool_args, to_openai_msg

DeltaCallback = Callable[[str], Awaitable[None]]


def _extract_sse_json(line: str) -> dict[str, Any] | None:
    raw = line.strip()
    if not raw.startswith("data:"):
        return None
    payload = raw[5:].strip()
    if not payload or payload == "[DONE]":
        return None
    try:
        parsed = json.loads(payload)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


async def stream_openai_compat_tools(
    url: str,
    api_key: str,
    model: str,
    messages: list[LLMMessage],
    tools: list[ToolSpec],
    provider_id: str,
    on_delta: DeltaCallback | None = None,
    timeout_s: float = 60.0,
) -> LLMToolResponse:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload: dict[str, Any] = {
        "model": model,
        "temperature": 0.2,
        "stream": True,
        "messages": [to_openai_msg(m) for m in messages],
    }
    if tools:
        payload["tools"] = [
            {
                "type": "function",
                "function": {"name": t.name, "description": t.description, "parameters": t.parameters},
            }
            for t in tools
        ]
        payload["tool_choice"] = "auto"

    text_chunks: list[str] = []
    tc_buf: dict[int, dict[str, str]] = {}
    tokens_in = 0
    tokens_out = 0
    t0 = time.perf_counter()

    async with (
        httpx.AsyncClient(timeout=timeout_s) as client,
        client.stream("POST", url, headers=headers, json=payload) as resp,
    ):
        if resp.status_code >= 400:
            await resp.aread()
        resp.raise_for_status()
        async for line in resp.aiter_lines():
            event = _extract_sse_json(line)
            if event is None:
                continue
            if isinstance(event.get("usage"), dict):
                tokens_in = int(event["usage"].get("prompt_tokens", tokens_in))
                tokens_out = int(event["usage"].get("completion_tokens", tokens_out))
            choices = event.get("choices") or []
            if not choices:
                continue
            delta = choices[0].get("delta") or {}
            if content_piece := delta.get("content"):
                piece = str(content_piece)
                text_chunks.append(piece)
                if on_delta is not None:
                    await on_delta(piece)
            for frag in delta.get("tool_calls") or []:
                idx = int(frag.get("index", 0))
                slot = tc_buf.setdefault(idx, {"id": "", "name": "", "args": ""})
                if frag.get("id"):
                    slot["id"] = str(frag["id"])
                fn = frag.get("function") or {}
                if fn.get("name"):
                    slot["name"] += str(fn["name"])
                if fn.get("arguments"):
                    slot["args"] += str(fn["arguments"])

    calls = tuple(
        ToolCall(
            id=slot["id"] or f"tc-{uuid.uuid4().hex[:8]}",
            name=slot["name"],
            arguments=parse_tool_args(slot["args"]),
        )
        for _idx, slot in sorted(tc_buf.items())
        if slot["name"]
    )
    return LLMToolResponse(
        provider=provider_id,
        model=model,
        content="".join(text_chunks),
        tool_calls=calls,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        latency_ms=round((time.perf_counter() - t0) * 1000, 1),
    )


def build_gemini_tool_payload(messages: list[LLMMessage], tools: list[ToolSpec]) -> dict[str, Any]:
    sys_parts = [m.content for m in messages if m.role == "system" and m.content]
    contents: list[dict[str, Any]] = []
    for m in messages:
        if m.role == "system":
            continue
        if m.role == "tool":
            fn_resp = {"name": m.name or "tool", "response": {"output": m.content}}
            contents.append({"role": "user", "parts": [{"functionResponse": fn_resp}]})
        elif m.role == "assistant":
            parts: list[dict[str, Any]] = [{"text": m.content}] if m.content else []
            for tc in m.tool_calls:
                parts.append({"functionCall": {"name": tc.name, "args": tc.arguments}})
            contents.append({"role": "model", "parts": parts or [{"text": ""}]})
        else:
            contents.append({"role": "user", "parts": [{"text": m.content}]})
    payload: dict[str, Any] = {"contents": contents, "generationConfig": {"temperature": 0.2}}
    if sys_parts:
        payload["system_instruction"] = {"parts": [{"text": "\n".join(sys_parts)}]}
    if tools:
        decls = [{"name": t.name, "description": t.description, "parameters": t.parameters} for t in tools]
        payload["tools"] = [{"function_declarations": decls}]
    return payload


async def stream_gemini_tools(
    api_key: str,
    model: str,
    messages: list[LLMMessage],
    tools: list[ToolSpec],
    on_delta: DeltaCallback | None = None,
    timeout_s: float = 60.0,
) -> LLMToolResponse:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse"
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
    payload = build_gemini_tool_payload(messages, tools)

    texts: list[str] = []
    calls: list[ToolCall] = []
    tokens_in = 0
    tokens_out = 0
    t0 = time.perf_counter()

    async with (
        httpx.AsyncClient(timeout=timeout_s) as client,
        client.stream("POST", url, headers=headers, json=payload) as resp,
    ):
        if resp.status_code >= 400:
            await resp.aread()
        resp.raise_for_status()
        async for line in resp.aiter_lines():
            event = _extract_sse_json(line)
            if event is None:
                continue
            if isinstance(event.get("usageMetadata"), dict):
                with contextlib.suppress(Exception):
                    tokens_in = int(event["usageMetadata"].get("promptTokenCount", tokens_in))
                    tokens_out = int(event["usageMetadata"].get("candidatesTokenCount", tokens_out))
            parts = event.get("candidates", [{}])[0].get("content", {}).get("parts", [])
            for p in parts:
                if p.get("text"):
                    piece = str(p["text"])
                    texts.append(piece)
                    if on_delta is not None:
                        await on_delta(piece)
                if "functionCall" in p and isinstance(p["functionCall"], dict):
                    fc = p["functionCall"]
                    calls.append(
                        ToolCall(
                            id=f"gm-{uuid.uuid4().hex[:8]}",
                            name=str(fc.get("name", "")),
                            arguments=dict(fc.get("args") or {}),
                        )
                    )

    return LLMToolResponse(
        provider="gemini-free",
        model=model,
        content="".join(texts),
        tool_calls=tuple(calls),
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        latency_ms=round((time.perf_counter() - t0) * 1000, 1),
    )
