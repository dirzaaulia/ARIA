# A.R.I.A. — Local-First Multi-Agent Engineering Control Plane

A.R.I.A. is a standalone, local-first, **zero-cost (`$0`)** multi-agent engineering control plane built with **Clean Architecture**, **LangGraph**, **PostgreSQL (`pgvector`)**, **Agent Client Protocol (`agy acp`)**, **Model Context Protocol (`mcp`)**, and a **Next.js** Control Center UI.

---

## Architecture

A.R.I.A. enforces strict unidirectional dependencies across four layers:

```text
domain/  <--  application/  <--  infrastructure/ & presentation/
```

- **`domain/`**: 100% pure Python entities, domain events, safety policies, and port protocols (zero framework or SDK imports).
- **`application/`**: LangGraph self-healing orchestration (`plan -> context -> approval_gate -> execute -> verify -> review`), progressive-disclosure `ContextEngine`, `QualityGateService`, and conversation/mission services.
- **`infrastructure/`**: PostgreSQL + `pgvector` + `FastEmbed` ONNX (`384`-dim) hybrid memory, Alembic migrations, `agy acp` stdio adapter, config-driven `MCPRegistry`, `$0` REST LLM router with circuit breaker & jittered backoff, Git worktree isolation, and OpenTelemetry-to-Postgres JSONB + structured JSON logging.
- **`presentation/`**: FastAPI REST + WebSocket API with Bearer token auth guard, sliding-window rate limiter, security headers, and `/health/ready` probe.
- **`apps/web/`**: Next.js 15 + React 19 + TypeScript + Tailwind v4 + Monaco Diff Editor + Zustand + TanStack Query.

```mermaid
flowchart LR
    UI["Control Center UI (Next.js)"] -->|REST + WebSocket| API["FastAPI Control Plane"]
    API --> LG["LangGraph Orchestrator"]
    LG --> Plan["plan"] --> Ctx["context (pgvector + repo map)"]
    Ctx --> Gate["approval_gate (interrupt)"]
    Gate -->|approved| Exec["execute (agy acp / $0 LLM)"]
    Exec --> Verify["verify (stack checks)"]
    Verify -->|failed & retries < max| Exec
    Verify -->|passed| Review["review (Code Reviewer)"] --> End((END))
```

---

## Key Capabilities

- **Isolated Git Worktrees:** Every conversation thread and mission runs in an isolated `.aria-worktrees/<id>` branch with in-UI Monaco diff inspection, merge, and discard controls.
- **Self-Healing Orchestration:** Failed verification automatically feeds errors back into `execute` (bounded by `ARIA_MAX_VERIFY_RETRIES`) and runs an automated `code_reviewer` pass in `mission` mode.
- **Zero-Cost (`$0`) Perpetual Stack:** Local `FastEmbed` embeddings (`BAAI/bge-small-en-v1.5`), local Postgres `pgvector` + `tsvector` hybrid search, `agy acp`, `edge-tts` voice synthesis, and free-tier REST LLM failover (Google AI Studio, Groq, OpenRouter `:free`) protected by a per-provider circuit breaker.
- **Security & Remote Access Ready:** Ephemeral `http.extraHeader` git cloning (no plaintext tokens in `.git/config`), 2 MB workspace file-read guard, path-traversal protection on file & diff endpoints, rate limiting on heavy endpoints, and automatic Bearer token enforcement (`ARIA_API_TOKEN`) for remote/Tailscale access.
- **Cross-Platform:** Runs natively on Windows (`win32`) and macOS/Linux (`darwin`/`linux`).

---

## Quick Start

### 1. Prerequisites
- Python `>= 3.13` & [`uv`](https://docs.astral.sh/uv/)
- Node.js `>= 22` & `npm`
- Git & Docker (or a local PostgreSQL 17 instance with `pgvector`)
- Optional: Antigravity CLI (`agy`) for ACP agent sessions, `android` CLI for Android/KMP verification

### 2. Start PostgreSQL (`pgvector`)
```bash
docker compose -f infra/postgres/docker-compose.yml up -d
```

### 3. Configure Environment Files
Copy the example templates and fill in your local values (never commit `.env` files):
- Root / Backend: copy `.env.example` (or `apps/api/.env.example`) to `apps/api/.env`
- Frontend: copy `apps/web/.env.local.example` to `apps/web/.env.local`

### 4. Install Dependencies & Run Migrations
```bash
# Backend
cd apps/api
uv sync
uv run alembic upgrade head
uv run python -m aria.doctor

# Frontend
cd ../web
npm install
```

*(macOS users can also run `./infra/scripts/setup-macos.sh`.)*

### 5. Launch Control Plane
- **Windows:** `./infra/scripts/dev.ps1`
- **macOS / Linux:** `./infra/scripts/dev.sh`

Open `http://localhost:3000`, register a local workspace folder (`+ Add`), and start a conversation thread.

---

## Remote Access (Optional via Tailscale HTTPS)

1. Set a strong `ARIA_API_TOKEN` in `apps/api/.env`.
2. Expose the UI and API over your private Tailnet:
   ```powershell
   ./infra/scripts/tailscale-serve.ps1
   ```
3. When opening the remote URL, enter your `ARIA_API_TOKEN` in the UI prompt (or via the key icon in the top bar).

---

## Verification Gates & CI

Both backend and frontend enforce strict quality gates (also automated in `.github/workflows/ci.yml` alongside a live `pgvector` smoke test):

```bash
# Backend (from apps/api)
uv run python ../../.openspec/tools/validate_architecture.py
uv run ruff check src tests
uv run pyright
uv run pytest

# Frontend (from apps/web)
npx tsc --noEmit
npm run lint
npm test
npm run build
```
