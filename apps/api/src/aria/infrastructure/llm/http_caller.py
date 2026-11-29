"""Shared $0 REST HTTP callers for Gemini & OpenAI-compatible text and tool-calling endpoints."""

import json
import time
import uuid
from typing import Any

import httpx

from aria.domain.agent_tools import LLMMessage, LLMToolResponse, ToolCall, ToolSpec


def _parse_tool_args(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            return dict(parsed) if isinstance(parsed, dict) else {"raw": raw}
        except Exception:
            return {"raw": raw}
    return {}


async def call_gemini_rest(
    api_key: str,
    model: str,
    system: str,
    prompt: str,
    timeout_s: float = 45.0,
) -> dict[str, Any]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
    payload: dict[str, Any] = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2},
    }
    if system:
        payload["system_instruction"] = {"parts": [{"text": system}]}
    t0 = time.perf_counter()
    async with httpx.AsyncClient(timeout=timeout_s) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
    parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    text_out = "".join(str(p.get("text", "")) for p in parts)
    usage = data.get("usageMetadata", {})
    return {
        "provider": "gemini-free",
        "model": model,
        "content": text_out,
        "tokens_in": int(usage.get("promptTokenCount", 0)),
        "tokens_out": int(usage.get("candidatesTokenCount", 0)),
        "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
    }


async def call_openai_compat_rest(
    url: str,
    api_key: str,
    model: str,
    system: str,
    prompt: str,
    provider_id: str,
    timeout_s: float = 45.0,
) -> dict[str, Any]:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    messages = (
        [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
        if system
        else [{"role": "user", "content": prompt}]
    )
    payload = {"model": model, "temperature": 0.2, "messages": messages}
    t0 = time.perf_counter()
    async with httpx.AsyncClient(timeout=timeout_s) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
    choice = data.get("choices", [{}])[0].get("message", {}).get("content", "")
    usage = data.get("usage", {})
    return {
        "provider": provider_id,
        "model": model,
        "content": str(choice or ""),
        "tokens_in": int(usage.get("prompt_tokens", 0)),
        "tokens_out": int(usage.get("completion_tokens", 0)),
        "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
    }


def _to_openai_msg(m: LLMMessage) -> dict[str, Any]:
    if m.role == "tool":
        return {"role": "tool", "tool_call_id": m.tool_call_id or "call_0", "content": m.content}
    if m.tool_calls:
        return {
            "role": "assistant",
            "content": m.content or None,
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)},
                }
                for tc in m.tool_calls
            ],
        }
    return {"role": m.role, "content": m.content}


async def call_openai_compat_tools(
    url: str,
    api_key: str,
    model: str,
    messages: list[LLMMessage],
    tools: list[ToolSpec],
    provider_id: str,
    timeout_s: float = 60.0,
) -> LLMToolResponse:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload: dict[str, Any] = {
        "model": model,
        "temperature": 0.2,
        "messages": [_to_openai_msg(m) for m in messages],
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

    t0 = time.perf_counter()
    async with httpx.AsyncClient(timeout=timeout_s) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()

    msg = data.get("choices", [{}])[0].get("message", {})
    calls = tuple(
        ToolCall(
            id=str(tc.get("id") or f"tc-{uuid.uuid4().hex[:8]}"),
            name=str(tc.get("function", {}).get("name", "")),
            arguments=_parse_tool_args(tc.get("function", {}).get("arguments")),
        )
        for tc in (msg.get("tool_calls") or [])
        if tc.get("function", {}).get("name")
    )
    usage = data.get("usage", {})
    return LLMToolResponse(
        provider=provider_id,
        model=model,
        content=str(msg.get("content") or ""),
        tool_calls=calls,
        tokens_in=int(usage.get("prompt_tokens", 0)),
        tokens_out=int(usage.get("completion_tokens", 0)),
        latency_ms=round((time.perf_counter() - t0) * 1000, 1),
    )


async def call_gemini_tools(
    api_key: str,
    model: str,
    messages: list[LLMMessage],
    tools: list[ToolSpec],
    timeout_s: float = 60.0,
) -> LLMToolResponse:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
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

    t0 = time.perf_counter()
    async with httpx.AsyncClient(timeout=timeout_s) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()

    resp_parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    texts: list[str] = []
    calls: list[ToolCall] = []
    for p in resp_parts:
        if "text" in p and p["text"]:
            texts.append(str(p["text"]))
        if "functionCall" in p and isinstance(p["functionCall"], dict):
            fc = p["functionCall"]
            calls.append(
                ToolCall(
                    id=f"gm-{uuid.uuid4().hex[:8]}",
                    name=str(fc.get("name", "")),
                    arguments=dict(fc.get("args") or {}),
                )
            )
    usage = data.get("usageMetadata", {})
    return LLMToolResponse(
        provider="gemini-free",
        model=model,
        content="".join(texts),
        tool_calls=tuple(calls),
        tokens_in=int(usage.get("promptTokenCount", 0)),
        tokens_out=int(usage.get("candidatesTokenCount", 0)),
        latency_ms=round((time.perf_counter() - t0) * 1000, 1),
    )
