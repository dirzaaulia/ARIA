"""Shared $0 REST HTTP callers for Gemini & OpenAI-compatible LLM endpoints."""

import time
from typing import Any

import httpx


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
        "content": str(choice),
        "tokens_in": int(usage.get("prompt_tokens", 0)),
        "tokens_out": int(usage.get("completion_tokens", 0)),
        "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
    }
