# AGENTS.md — A.R.I.A. Engineering Rules

## Architecture & Principles
- **Clean Architecture (Strict Unidirectional Dependencies):**
  `domain/` ← `application/` ← `infrastructure/` & `presentation/`
- `domain/` must remain **100% pure Python** with **zero** imports from FastAPI, LangGraph, SQLAlchemy, ACP SDK, MCP SDK, or HTTP clients.
- **File Size Limit:** Every `.py`, `.ts`, and `.tsx` file must stay strictly **`< 250` lines** (target `< 150` lines).
- **Zero-Cost (`$0`) Perpetual Constraint:** Never introduce paid APIs or credentials. Default to `FastEmbed` local ONNX embeddings (`384` dims), PostgreSQL `pgvector` + `tsvector` hybrid search, OpenTelemetry → Postgres JSONB, `agy acp`, and `$0` REST tiers (Google AI Studio Free / Groq Free / OpenRouter `:free`).
- **Cross-Platform OS Neutrality:** Works cleanly on Windows (`win32`) and macOS (`darwin`). Always use `pathlib.Path`, never hardcode `C:\Users\...`.

## Verification Gates
- Backend: `uv run python ../../.openspec/tools/validate_architecture.py && uv run ruff check src tests && uv run pyright && uv run pytest`
- Frontend: `npx tsc --noEmit && npm run lint && npm run build`
