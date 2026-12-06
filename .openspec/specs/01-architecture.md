# Spec 01 — Clean Architecture & Engineering Constraints

## Unidirectional Dependency Rule
- `domain/` <- `application/` <- `infrastructure/` & `presentation/`
- `domain/` MUST remain 100% pure Python with zero imports from FastAPI, LangGraph, SQLAlchemy, ACP, MCP, WebAuthn, or HTTP clients.

## File Size & Modularity
- Every `.py`, `.ts`, and `.tsx` file MUST stay strictly `< 250` lines (target `< 150` lines).
- Enforced automatically by `.openspec/tools/validate_architecture.py` across both `apps/api/src` and `apps/web/src`.

## Zero-Cost (`$0`) Perpetual Constraint
- Local ONNX embeddings (`FastEmbed`, `BAAI/bge-small-en-v1.5`, 384 dims) + PostgreSQL `pgvector` + `tsvector` hybrid search.
- Dual execution engines: `agy acp` stdio pool AND `NativeCodingAgent` (`$0` ReAct tool-calling over Google AI Studio Free, Groq, OpenRouter `:free`, SambaNova, NVIDIA NIM, Cloudflare Workers AI, Ollama local).
- Local `$0` voice (`edge-tts`) and `$0` web fetch/search (`web_tools.py`, SSRF-guarded).
- Cross-platform (`win32`, `darwin`, `linux`) using `pathlib.Path` exclusively.
- **Real-Data-Only & Anti-Mock Policy:** Production APIs and UI MUST surface only verified real telemetry (no dummy/mock values or guessed quota caps); agents MUST verify official docs online when unsure and call `ask_user` whenever data is missing or infeasible.
