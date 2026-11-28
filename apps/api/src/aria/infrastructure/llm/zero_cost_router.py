"""Zero-cost REST LLM failover router ($0 tier: Google AI Studio, Groq, OpenRouter :free)."""

import logging
import time
from typing import Any

import httpx

from aria.domain.entities import AgentRole
from aria.infrastructure.config.settings import Settings
from aria.infrastructure.llm.circuit_breaker import ProviderCircuitBreaker, retry_transient

logger = logging.getLogger("aria.llm_router")


def _split_models(raw: str) -> list[str]:
    return [m.strip() for m in raw.split(",") if m.strip()]


class ZeroCostLLMRouter:
    """Implements LLMRouterPort using multi-model $0 fallback chains with circuit breaker."""

    def __init__(self, settings: Settings, breaker: ProviderCircuitBreaker | None = None) -> None:
        self._settings = settings
        self._breaker = breaker or ProviderCircuitBreaker(failure_threshold=3, cooldown_s=60.0)

    def provider_status(self) -> list[dict[str, Any]]:
        gemini_m = _split_models(self._settings.gemini_models)
        groq_m = _split_models(self._settings.groq_models)
        or_m = _split_models(self._settings.openrouter_models)
        specs = [
            ("gemini-free", "Google AI Studio (Free Tier)", gemini_m, bool(self._settings.gemini_api_key)),
            ("groq-free", "Groq Cloud (Free Tier)", groq_m, bool(self._settings.groq_api_key)),
            (
                "openrouter-free",
                "OpenRouter (:free & Stealth)",
                or_m,
                bool(self._settings.openrouter_api_key),
            ),
        ]
        out: list[dict[str, Any]] = []
        for pid, name, models, configured in specs:
            primary = models[0] if models else ""
            snap = self._breaker.snapshot(f"{pid}:{primary}" if primary else pid)
            out.append(
                {
                    "id": pid,
                    "name": name,
                    "model": " -> ".join(models),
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
        for key, caller in self._build_candidates(system, prompt):
            if not self._breaker.allow_request(key):
                errors.append(f"{key}: circuit_open")
                continue
            try:
                res = await retry_transient(caller)
                self._breaker.record_success(key)
                res["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
                return res
            except Exception as exc:
                self._breaker.record_failure(key, str(exc))
                errors.append(f"{key}: {exc}")
        raise RuntimeError(f"All $0 REST LLM providers unavailable for {role.value}: {'; '.join(errors)}")

    def _build_candidates(self, system: str, prompt: str) -> list[tuple[str, Any]]:
        out: list[tuple[str, Any]] = []
        if self._settings.gemini_api_key:
            for m in _split_models(self._settings.gemini_models):
                out.append((f"gemini-free:{m}", lambda mdl=m: self._call_gemini(system, prompt, mdl)))
        if self._settings.groq_api_key:
            for m in _split_models(self._settings.groq_models):
                out.append(
                    (
                        f"groq-free:{m}",
                        lambda mdl=m: self._call_openai_compat(
                            "https://api.groq.com/openai/v1/chat/completions",
                            self._settings.groq_api_key,
                            mdl,
                            system,
                            prompt,
                            "groq-free",
                        ),
                    )
                )
        if self._settings.openrouter_api_key:
            for m in _split_models(self._settings.openrouter_models):
                out.append(
                    (
                        f"openrouter-free:{m}",
                        lambda mdl=m: self._call_openai_compat(
                            "https://openrouter.ai/api/v1/chat/completions",
                            self._settings.openrouter_api_key,
                            mdl,
                            system,
                            prompt,
                            "openrouter-free",
                        ),
                    )
                )
        return out

    async def discover_live_free_models(self) -> dict[str, list[str]]:
        catalog: dict[str, list[str]] = {"gemini": [], "groq": [], "openrouter": []}
        async with httpx.AsyncClient(timeout=15.0) as client:
            if self._settings.gemini_api_key:
                try:
                    r = await client.get(
                        "https://generativelanguage.googleapis.com/v1beta/models",
                        headers={"x-goog-api-key": self._settings.gemini_api_key},
                    )
                    if r.status_code == 200:
                        catalog["gemini"] = [
                            m["name"].replace("models/", "")
                            for m in r.json().get("models", [])
                            if "generateContent" in m.get("supportedGenerationMethods", [])
                        ]
                except Exception:
                    pass
            if self._settings.groq_api_key:
                try:
                    r = await client.get(
                        "https://api.groq.com/openai/v1/models",
                        headers={"Authorization": f"Bearer {self._settings.groq_api_key}"},
                    )
                    if r.status_code == 200:
                        catalog["groq"] = [
                            m["id"]
                            for m in r.json().get("data", [])
                            if not any(x in m["id"] for x in ("whisper", "guard", "orpheus"))
                        ]
                except Exception:
                    pass
            if self._settings.openrouter_api_key:
                try:
                    r = await client.get(
                        "https://openrouter.ai/api/v1/models",
                        headers={"Authorization": f"Bearer {self._settings.openrouter_api_key}"},
                    )
                    if r.status_code == 200:
                        catalog["openrouter"] = [
                            m["id"]
                            for m in r.json().get("data", [])
                            if ":free" in m["id"]
                            or "stealth/" in m["id"]
                            or (
                                m.get("pricing", {}).get("prompt") == "0"
                                and m.get("pricing", {}).get("completion") == "0"
                            )
                        ]
                except Exception:
                    pass
        return catalog

    async def _call_gemini(
        self, system: str, prompt: str, model: str = "gemini-3-flash-preview"
    ) -> dict[str, Any]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        headers = {"x-goog-api-key": self._settings.gemini_api_key, "Content-Type": "application/json"}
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
            "model": model,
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
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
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
