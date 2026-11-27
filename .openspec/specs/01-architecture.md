# Spec 01 — Clean Architecture & Engineering Constraints

## Unidirectional Dependency Rule
- `domain/` <- `application/` <- `infrastructure/` & `presentation/`
- `domain/` MUST remain 100% pure Python with zero imports from FastAPI, LangGraph, SQLAlchemy, ACP, MCP, or HTTP clients.

## File Size & Modularity
- Every `.py`, `.ts`, and `.tsx` file MUST stay strictly `< 250` lines (target `< 150` lines).
- Enforced automatically by `.openspec/tools/validate_architecture.py`.

## Zero-Cost (`$0`) Perpetual Constraint
- Local ONNX embeddings (`FastEmbed`, 384 dims) + PostgreSQL `pgvector` + `tsvector` hybrid search.
- `agy acp` stdio agent sessions + `$0` REST LLM failover (Google AI Studio Free, Groq Free, OpenRouter `:free`).
- Cross-platform (`win32`, `darwin`, `linux`) using `pathlib.Path`.
