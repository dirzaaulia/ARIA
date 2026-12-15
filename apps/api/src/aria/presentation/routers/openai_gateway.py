"""OpenAI-compatible Central $0 LLM & Embeddings Gateway (`/v1/*`)."""

import asyncio
import hmac
import json
import time
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from aria.domain.entities import AgentRole
from aria.infrastructure.llm.router_helpers import rank_registry_models
from aria.presentation.auth import verify_api_token
from aria.presentation.container import AppContainer

_LOCAL_EMBED_MODELS = frozenset(
    {
        "BAAI/bge-small-en-v1.5",
        "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        "sentence-transformers/paraphrase-multilingual-mpnet-base-v2",
    }
)


async def verify_v1_token(request: Request) -> None:
    """Allow scoped ARIA_GATEWAY_TOKENS on /v1/* only, or fall back to full owner auth."""
    c: AppContainer = request.app.state.container
    auth_hdr = request.headers.get("Authorization", "")
    provided = auth_hdr[7:].strip() if auth_hdr.lower().startswith("bearer ") else ""
    gw_tokens = [t.strip() for t in c.settings.gateway_tokens.split(",") if t.strip()]
    if provided and any(hmac.compare_digest(provided.encode(), t.encode()) for t in gw_tokens):
        return
    await verify_api_token(request)


router = APIRouter(
    prefix="/v1",
    tags=["OpenAI-Compatible $0 Gateway"],
    dependencies=[Depends(verify_v1_token)],
)


class ChatMessageIn(BaseModel):
    role: str
    content: str | list[Any] = ""


class ChatCompletionsRequest(BaseModel):
    model: str = "auto"
    messages: list[ChatMessageIn] = Field(..., min_length=1)
    stream: bool = False


class EmbeddingsRequest(BaseModel):
    model: str = "BAAI/bge-small-en-v1.5"
    input: str | list[str]


@lru_cache(maxsize=3)
def _embedder(model_name: str) -> Any:
    from fastembed import TextEmbedding

    return TextEmbedding(model_name=model_name)


def _embed_local_sync(model_name: str, texts: list[str]) -> list[list[float]]:
    vecs = list(_embedder(model_name).embed(texts))
    return [[float(x) for x in v.tolist()] for v in vecs]


def _flatten_content(raw: str | list[Any]) -> str:
    if isinstance(raw, str):
        return raw
    parts: list[str] = []
    for item in raw:
        if isinstance(item, dict) and item.get("type") == "text":
            parts.append(str(item.get("text", "")))
    return "\n".join(parts)


@router.get("/models")
async def list_v1_models(request: Request) -> dict[str, Any]:
    c: AppContainer = request.app.state.container
    raw = await c.model_registry_repo.list_models()
    ranked = rank_registry_models(
        raw, AgentRole.IMPLEMENTER, False, datetime.now(UTC), privacy=c.settings.build_work_privacy_config()
    )
    now_ts = int(time.time())
    data: list[dict[str, Any]] = [
        {"id": "auto", "object": "model", "created": now_ts, "owned_by": "aria-gateway"},
        {"id": "smart-review", "object": "model", "created": now_ts, "owned_by": "aria-gateway"},
    ]
    for m in ranked:
        data.append(
            {
                "id": m.id,
                "object": "model",
                "created": now_ts,
                "owned_by": m.gateway,
                "benchmark_score": m.benchmark_score,
            }
        )
    for emb in sorted(_LOCAL_EMBED_MODELS):
        data.append({"id": emb, "object": "model", "created": now_ts, "owned_by": "fastembed-local"})
    if c.settings.cloudflare_api_token and c.settings.cloudflare_account_id:
        data.append({"id": "BAAI/bge-m3", "object": "model", "created": now_ts, "owned_by": "cloudflare-ai"})
    return {"object": "list", "data": data}


@router.post("/chat/completions", response_model=None)
async def chat_completions(
    body: ChatCompletionsRequest, request: Request
) -> dict[str, Any] | StreamingResponse:
    c: AppContainer = request.app.state.container
    sys_parts: list[str] = []
    conv_parts: list[str] = []
    for msg in body.messages:
        txt = _flatten_content(msg.content)
        if msg.role == "system":
            sys_parts.append(txt)
        else:
            conv_parts.append(f"[{msg.role}]\n{txt}")
    role = AgentRole.CODE_REVIEWER if "review" in body.model.lower() else AgentRole.IMPLEMENTER
    res = await c.llm_router.complete("\n\n".join(sys_parts), "\n\n".join(conv_parts), role)
    text = str(res.get("text", ""))
    model_used = str(res.get("model", body.model))
    cid = f"chatcmpl-{uuid.uuid4().hex[:16]}"
    now_ts = int(time.time())

    if body.stream:

        async def _sse() -> AsyncGenerator[str]:
            chunk = {
                "id": cid,
                "object": "chat.completion.chunk",
                "created": now_ts,
                "model": model_used,
                "choices": [
                    {"index": 0, "delta": {"role": "assistant", "content": text}, "finish_reason": "stop"}
                ],
            }
            yield f"data: {json.dumps(chunk)}\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(_sse(), media_type="text/event-stream")

    return {
        "id": cid,
        "object": "chat.completion",
        "created": now_ts,
        "model": model_used,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
        "usage": {
            "prompt_tokens": int(res.get("tokens_in", 0)),
            "completion_tokens": int(res.get("tokens_out", 0)),
            "total_tokens": int(res.get("tokens_in", 0)) + int(res.get("tokens_out", 0)),
        },
    }


@router.post("/embeddings")
async def create_embeddings(body: EmbeddingsRequest, request: Request) -> dict[str, Any]:
    c: AppContainer = request.app.state.container
    texts = [body.input] if isinstance(body.input, str) else list(body.input)
    if not texts:
        raise HTTPException(status_code=400, detail="input must not be empty")

    if body.model in _LOCAL_EMBED_MODELS:
        vecs = await asyncio.to_thread(_embed_local_sync, body.model, texts)
    elif body.model in {"BAAI/bge-m3", "@cf/baai/bge-m3"}:
        tok = c.settings.cloudflare_api_token.strip()
        acct = c.settings.cloudflare_account_id.strip()
        if not tok or not acct:
            raise HTTPException(
                status_code=400,
                detail="BAAI/bge-m3 requires CLOUDFLARE_API_TOKEN + CLOUDFLARE_ACCOUNT_ID on the gateway.",
            )
        url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/@cf/baai/bge-m3"
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.post(url, headers={"Authorization": f"Bearer {tok}"}, json={"text": texts})
            r.raise_for_status()
            vecs = list(r.json().get("result", {}).get("data", []))
    else:
        avail = ", ".join(sorted(_LOCAL_EMBED_MODELS))
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported embedding model '{body.model}'. Local: {avail}; or BAAI/bge-m3 (CF AI).",
        )

    return {
        "object": "list",
        "model": body.model,
        "data": [{"object": "embedding", "index": i, "embedding": v} for i, v in enumerate(vecs)],
    }
