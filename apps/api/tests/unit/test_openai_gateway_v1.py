"""Tests for Central $0 OpenAI-compatible /v1/* gateway and scoped ARIA_GATEWAY_TOKENS."""

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from aria.infrastructure.config.settings import Settings
from aria.presentation.main import create_app


def test_v1_gateway_scoped_auth_models_chat_and_embeddings(tmp_path: Path) -> None:
    db_path = tmp_path / "gw.db"
    cfg = Settings(
        database_url=f"sqlite:///{db_path.as_posix()}",
        api_token="owner-secret-tok",
        gateway_tokens="app-gw-secret-1",
        require_auth_on_remote=True,
    )
    app = create_app(cfg)
    with TestClient(app) as client:
        assert client.get("/v1/models").status_code == 401
        gw_hdrs = {"Authorization": "Bearer app-gw-secret-1"}
        assert client.get("/api/workspaces", headers=gw_hdrs).status_code == 401

        r_models = client.get("/v1/models", headers=gw_hdrs)
        assert r_models.status_code == 200
        ids = {m["id"] for m in r_models.json()["data"]}
        assert "auto" in ids
        assert "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2" in ids

        app.state.container.llm_router.complete = AsyncMock(
            return_value={
                "text": "hello from v1",
                "model": "gemini-3.8-flash",
                "tokens_in": 5,
                "tokens_out": 3,
            }
        )
        r_chat = client.post(
            "/v1/chat/completions",
            headers=gw_hdrs,
            json={"model": "auto", "messages": [{"role": "user", "content": "hi"}]},
        )
        assert r_chat.status_code == 200
        body: dict[str, Any] = r_chat.json()
        assert body["choices"][0]["message"]["content"] == "hello from v1"
        assert body["model"] == "gemini-3.8-flash"

        r_bad_emb = client.post(
            "/v1/embeddings",
            headers=gw_hdrs,
            json={"model": "BAAI/bge-m3", "input": "halo"},
        )
        assert r_bad_emb.status_code == 400
