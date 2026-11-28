"""Zero-cost REST LLM failover router ($0 tier: Google AI Studio, Groq, OpenRouter :free)."""

import logging
import time
from typing import Any

import httpx

from aria.domain.entities import AgentRole
from aria.infrastructure.config.settings import Settings
from aria.infrastructure.llm.circuit_breaker import ProviderCircuitBreaker, retry_transient

logger = logging.getLogger("aria.llm_router")


class ZeroCostLLMRouter:
    """Implements LLMRouterPort strictly using $0 free-tier endpoints with circuit breaker."""

    def __init__(self, settings: Settings, breaker: ProviderCircuitBreaker | None = None) -> None:
        self._settings = settings
        self._breaker = breaker or ProviderCircuitBreaker(failure_threshold=3, cooldown_s=60.0)

    def provider_status(self) -> list[dict[str, Any]]:
        specs = [
            (
                "gemini-free",
                "Google AI Studio (Free Tier)",
                "gemini-3-flash-preview",
                bool(self._settings.gemini_api_key),
            ),
            (
                "groq-free",
                "Groq Cloud (Free Tier)",
                "qwen/qwen3.8-27b",
                bool(self._settings.groq_api_key),
            ),
            (
                "openrouter-free",
                "OpenRouter (:free)",
                "google/gemma-4-31b-it:free",
                bool(self._settings.openrouter_api_key),
            ),
        ]
        out: list[dict[str, Any]] = []
        for pid, name, model, configured in specs:
            snap = self._breaker.snapshot(pid)
            out.append(
                {
                    "id": pid,
                    "name": name,
                    "model": model,
                    "configured": configured,
                    "cost": "$0",
                    "circuit_state": snap["state"],
                    "failures": snap["failures"],
                    "last_error": snap["last_error"],
                }
            )
        return out

    async def complete(self, system: str, prompt: str, role: AgentRole) -> dict[str, Any]:
        errors: list[str] = []
        t0 = time.perf_counter()
        candidates = self._build_candidates(system, prompt)

        for pid, caller in candidates:
            if not self._breaker.allow_request(pid):
                errors.append(f"{pid}: circuit_open")
                continue
            try:
                res = await retry_transient(caller)
                self._breaker.record_success(pid)
                res["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
                return res
            except Exception as exc:
                self._breaker.record_failure(pid, str(exc))
                errors.append(f"{pid}: {exc}")

        raise RuntimeError(f"All $0 REST LLM providers unavailable for {role.value}: {'; '.join(errors)}")

    def _build_candidates(self, system: str, prompt: str) -> list[tuple[str, Any]]:
        out: list[tuple[str, Any]] = []
        if self._settings.gemini_api_key:
            out.append(("gemini-free", lambda: self._call_gemini(system, prompt)))
        if self._settings.groq_api_key:
            out.append(
                (
                    "groq-free",
                    lambda: self._call_openai_compat(
                        "https://api.groq.com/openai/v1/chat/completions",
                        self._settings.groq_api_key,
                        "qwen/qwen3.8-27b",
                        system,
                        prompt,
                        "groq-free",
                    ),
                )
            )
        if self._settings.openrouter_api_key:
            out.append(
                (
                    "openrouter-free",
                    lambda: self._call_openai_compat(
                        "https://openrouter.ai/api/v1/chat/completions",
                        self._settings.openrouter_api_key,
                        "google/gemma-4-31b-it:free",
                        system,
                        prompt,
                        "openrouter-free",
                    ),
                )
            )
        return out

    async def _call_gemini(self, system: str, prompt: str) -> dict[str, Any]:
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            "gemini-3-flash-preview:generateContent"
        )
        headers = {
            "x-goog-api-key": self._settings.gemini_api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2},
        }
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        text_out = "".join(str(p.get("text", "")) for p in parts)
        usage = data.get("usageMetadata", {})
        return {
            "provider": "gemini-free",
            "model": "gemini-3-flash-preview",
            "content": text_out,
            "tokens_in": int(usage.get("promptTokenCount", 0)),
            "tokens_out": int(usage.get("candidatesTokenCount", 0)),
        }

    async def _call_openai_compat(
        self, url: str, key: str, model: str, system: str, prompt: str, provider_id: str
    ) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        payload = {
            "model": model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
        }
        async with httpx.AsyncClient(timeout=45.0) as client:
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
        }
