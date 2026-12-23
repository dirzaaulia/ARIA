"""Live Hugging Face Hub trending open-weight model radar matched against $0 gateways."""

from typing import Any

import httpx

_HF_TRENDING_URL = (
    "https://huggingface.co/api/models"
    "?pipeline_tag=text-generation&sort=trendingScore&direction=-1&limit=18"
)
_FAMILY_MARKERS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("qwen4", ("qwen4", "qwen-4")),
    ("qwen3.8", ("qwen3.8", "qwen3")),
    ("deepseek-v4", ("deepseek-v4", "deepseek-v4.1")),
    ("deepseek-r1", ("deepseek-r1",)),
    ("nemotron-3", ("nemotron-3", "nemotron")),
    ("gemma-4", ("gemma-4", "gemma4")),
    ("glm-5", ("glm-5", "glm-4.7", "glm-4.5")),
    ("minimax-m3", ("minimax-m3", "minimax")),
    ("llama-4", ("llama-4", "llama-3.3")),
    ("kimi-k3", ("kimi-k3", "kimi")),
)


def _detect_family(model_id: str) -> str:
    low = model_id.lower()
    for fam, markers in _FAMILY_MARKERS:
        if any(m in low for m in markers):
            return fam
    return "open-weight"


def match_zero_cost_routes(hf_id: str, available_ids: list[str]) -> list[str]:
    """Match a Hugging Face repo ID to runnable $0 routes in jarvis-gateway or Ollama."""
    fam = _detect_family(hf_id)
    if fam == "open-weight":
        return []
    tokens = next((m for f, m in _FAMILY_MARKERS if f == fam), (fam,))
    hits = [aid for aid in available_ids if any(tok in aid.lower() for tok in tokens)]
    return hits[:4]


async def fetch_hf_trending_radar(available_ids: list[str], limit: int = 12) -> list[dict[str, Any]]:
    """Fetch top trending HF text-generation models and flag $0 runnable equivalents."""
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(_HF_TRENDING_URL, headers={"User-Agent": "ARIA-HF-Radar/1.0"})
            if resp.status_code != 200:
                return []
            items = resp.json()
    except Exception:
        return []

    out: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        hf_id = item["id"]
        routes = match_zero_cost_routes(hf_id, available_ids)
        out.append(
            {
                "id": hf_id,
                "likes": int(item.get("likes") or 0),
                "downloads": int(item.get("downloads") or 0),
                "family": _detect_family(hf_id),
                "zero_cost_routes": routes,
                "available_zero_cost": bool(routes),
            }
        )
        if len(out) >= limit:
            break
    return out
