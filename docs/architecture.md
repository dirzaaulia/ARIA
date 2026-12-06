# A.R.I.A. Architecture

## Clean Architecture Layers

```text
domain/  <--  application/  <--  infrastructure/ & presentation/
```

- **`domain/` (`apps/api/src/aria/domain/`)**: 100% pure Python dataclasses, enums, domain events, DLP/work-privacy policies, and port protocols. Zero imports from FastAPI, LangGraph, SQLAlchemy, ACP, MCP, WebAuthn, or HTTP clients.
- **`application/` (`apps/api/src/aria/application/`)**:
  - `orchestration/langgraph_engine.py`: Self-healing graph (`plan -> context -> approval_gate -> execute -> verify -> review -> END`) backed by `AsyncPostgresSaver`.
  - `context/context_engine.py`: Progressive-disclosure context builder (`ast_mapper.py` + `repo_ranker.py` + hybrid `pgvector` & FTS memory).
  - `quality/quality_gate.py`: Automated verification loops (`verify_feedback` retries up to `ARIA_MAX_VERIFY_RETRIES`).
  - `services/compaction.py`: Older-turn summarization to keep context lean.
- **`infrastructure/` (`apps/api/src/aria/infrastructure/`)**:
  - `acp/`: Warm `agy acp` stdio pool, multi-account switcher, rate-limit/quota cooldown.
  - `agent/`: `NativeCodingAgent` (`$0` ReAct engine), `rule_loader.py` (`AGENTS.md`, `.openspec/specs/*`, `SKILL.md`), `prompts.py` (anti-fake-data policy), `message_pruner.py`.
  - `tools/`: `ToolBelt` (`workspace_tools`, `git_ast_tools`, `android_tools`, SSRF-safe `$0` `web_tools`, `mcp_list_tools`/`mcp_call_tool`, `ask_user`, `delegate_subagent`).
  - `persistence/`: SQLAlchemy async models + Alembic migrations `0001`–`0005`.
- **`presentation/` (`apps/api/src/aria/presentation/`)**: FastAPI REST + WebSocket (`/api/ws/events`), WebAuthn Passkeys, Cloudflare Access RS256 JWT, rate-limiting middleware, security headers.
- **`apps/web/`**: Next.js 15 Control Center UI with Multi-Host Switcher (Oracle 24/7 vs Direct Local), Monaco Diff Editor, File Explorer, Artifact Gallery, Voice Live (`edge-tts`), and `/slash` Command Palette.

## Real-Data-Only & Anti-Mock Policy
All backend telemetry and UI indicators (including Antigravity account usage, model benchmarks, and diagnostics) display only verified observed values (`requests_count`, live status, cooldowns, errors) — never dummy data, mocked responses, or guessed quota limits. When required data or APIs are missing or infeasible, agents must verify online docs and pause via `ask_user` to confirm with the owner.
