"""Zero-cost REST LLM failover router ($0 tier: Google AI Studio, Groq, OpenRouter :free)."""

import logging
import time
from typing import Any

import httpx

from aria.domain.entities import AgentRole
from aria.infrastructure.config.settings import Settings

logger = logging.getLogger("aria.llm_router")


class ZeroCostLLMRouter:
    """Implements LLMRouterPort strictly using $0 free-tier endpoints."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._last_errors: dict[str, str] = {}

    def provider_status(self) -> list[dict[str, Any]]:
        return [
            {
                "id": "gemini-free",
                "name": "Google AI Studio (Free Tier)",
                "model": "gemini-2.5-flash",
                "configured": bool(self._settings.gemini_api_key),
                "cost": "$0",
                "last_error": self._last_errors.get("gemini"),
            },
            {
                "id": "groq-free",
                "name": "Groq Cloud (Free Tier)",
                "model": "llama-3.3-70b-versatile",
                "configured": bool(self._settings.groq_api_key),
                "cost": "$0",
                "last_error": self._last_errors.get("groq"),
            },
            {
                "id": "openrouter-free",
                "name": "OpenRouter (:free)",
                "model": "qwen/qwen3-coder:free",
                "configured": bool(self._settings.openrouter_api_key),
                "cost": "$0",
                "last_error": self._last_errors.get("openrouter"),
            },
        ]

    async def complete(self, system: str, prompt: str, role: AgentRole) -> dict[str, Any]:
        errors: list[str] = []
        t0 = time.perf_counter()

        if self._settings.gemini_api_key:
            try:
                res = await self._call_gemini(system, prompt)
                res["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
                return res
            except Exception as exc:
                self._last_errors["gemini"] = str(exc)
                errors.append(f"gemini: {exc}")

        if self._settings.groq_api_key:
            try:
                res = await self._call_openai_compat(
                    "https://api.groq.com/openai/v1/chat/completions",
                    self._settings.groq_api_key,
                    "llama-3.3-70b-versatile",
                    system,
                    prompt,
                    "groq-free",
                )
                res["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
                return res
            except Exception as exc:
                self._last_errors["groq"] = str(exc)
                errors.append(f"groq: {exc}")

        if self._settings.openrouter_api_key:
            try:
                res = await self._call_openai_compat(
                    "https://openrouter.ai/api/v1/chat/completions",
                    self._settings.openrouter_api_key,
                    "qwen/qwen3-coder:free",
                    system,
                    prompt,
                    "openrouter-free",
                )
                res["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
                return res
            except Exception as exc:
                self._last_errors["openrouter"] = str(exc)
                errors.append(f"openrouter: {exc}")

        raise RuntimeError(f"All $0 REST LLM providers unavailable for {role.value}: {'; '.join(errors)}")

    async def _call_gemini(self, system: str, prompt: str) -> dict[str, Any]:
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"gemini-2.5-flash:generateContent?key={self._settings.gemini_api_key}"
        )
        payload = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2},
        }
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        text_out = "".join(str(p.get("text", "")) for p in parts)
        usage = data.get("usageMetadata", {})
        self._last_errors.pop("gemini", None)
        return {
            "provider": "gemini-free",
            "model": "gemini-2.5-flash",
            "content": text_out,
            "tokens_in": int(usage.get("promptTokenCount", 0)),
            "tokens_out": int(usage.get("candidatesTokenCount", 0)),
        }

    async def _call_openai_compat(
        self, url: str, key: str, model: str, system: str, prompt: str, provider: str
    ) -> dict[str, Any]:
        payload = {
            "model": model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
        }
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(url, json=payload, headers={"Authorization": f"Bearer {key}"})
            resp.raise_for_status()
            data = resp.json()
        content = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})
        self._last_errors.pop(provider.split("-")[0], None)
        return {
            "provider": provider,
            "model": model,
            "content": content,
            "tokens_in": int(usage.get("prompt_tokens", 0)),
            "tokens_out": int(usage.get("completion_tokens", 0)),
        }
