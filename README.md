# A.R.I.A. — Local-First Multi-Agent Engineering Control Plane

A.R.I.A. is a standalone, local-first, **zero-cost (`$0`)** multi-agent engineering control plane built with **Clean Architecture**, **LangGraph**, **PostgreSQL (`pgvector`)**, **Agent Client Protocol (`agy acp`)**, **Native `$0` ReAct Engine**, **Model Context Protocol (`mcp`)**, and a **Next.js 15** Control Center UI.

---

## Architecture

```text
domain/  <--  application/  <--  infrastructure/ & presentation/
```

- **`domain/`**: 100% pure Python entities, domain events, safety policies, and port protocols (zero framework or SDK imports).
- **`application/`**: LangGraph self-healing orchestration (`plan -> context -> approval_gate -> execute -> verify -> review`), progressive-disclosure `ContextEngine`, `QualityGateService`, `compaction`, and conversation/mission services.
- **`infrastructure/`**: PostgreSQL + `pgvector` + `FastEmbed` ONNX (`384`-dim) hybrid memory, Alembic migrations (`0001`–`0005`), `agy acp` multi-profile stdio pool, `NativeCodingAgent` (`rule_loader`, `ask_user`, `web_fetch`/`web_search`, workspace/Git/AST/Android/MCP/subagent tools), `$0` REST LLM router with circuit breaker, Git worktree isolation, and OpenTelemetry-to-Postgres JSONB.
- **`presentation/`**: FastAPI REST + WebSocket API with owner-only Passkeys (WebAuthn), Cloudflare Access RS256 JWT / Tailscale CGNAT zero-click auth, 30-day DB-backed `HttpOnly` sessions, sliding-window rate limiter, and `/health/ready`.
- **`apps/web/`**: Next.js 15 + React 19 + TypeScript + Tailwind v4 + Monaco Diff Editor + Zustand + TanStack Query + Multi-Host Switcher (Oracle 24/7 + Direct Local) + `/slash` Command Palette.

---

## Key Capabilities

- **Dual-Engine Execution:** Run via **`agy acp`** (Antigravity CLI warm pool + multi-account profile switcher) or **Native `$0` ReAct Engine** (free-tier REST LLMs / local Ollama).
- **Always-On Rule & Anti-Fake-Data Enforcement:** `rule_loader` pins `AGENTS.md`, `.openspec/specs/*`, and matching `SKILL.md` into every turn; `ask_user` pauses cleanly for user clarification whenever data is missing or infeasible.
- **Isolated Git Worktrees & Monaco Diff:** Every thread/mission runs in `.aria-worktrees/<id>` with in-UI diff inspection, merge, and discard controls.
- **Owner-Only Multi-Mode Auth:**
  1. **Cloudflare Access Zero-Click** (RS256 JWKS verification)
  2. **Owner-Only WebAuthn Passkeys** (Windows Hello / TouchID / FaceID, 30-day sessions)
  3. **Owner-Only `aria open [--start]`** (local `~/.aria/local.env` + `#fragment` auto-pairing)
- **Work Privacy Mode & Strict Offline:** DLP secret redaction, branch guards, and `--strict-offline` local-only mode.

---

## Documentation

- [Architecture Overview](docs/architecture.md)
- [Authentication, Passkeys & Zero-Click Security](docs/authentication-and-security.md)
- [Oracle VPS 24/7 Deployment & Cloudflare DNS/SSL](docs/deployment-oracle-and-dns.md)
- [Migrating Daily Work from Antigravity to A.R.I.A.](docs/antigravity-migration-guide.md)
- OpenSpec Contracts: [.openspec/specs/](.openspec/specs/)

---

## Quick Start

```bash
# 1. Start PostgreSQL (pgvector)
docker compose -f infra/postgres/docker-compose.yml up -d

# 2. Backend (apps/api)
cd apps/api
uv sync
uv run alembic upgrade head
uv run python -m aria.doctor

# 3. Frontend (apps/web)
cd ../web
npm install

# 4. Launch Control Plane (Windows / macOS / Linux)
# Windows: ./infra/scripts/dev.ps1   |   macOS/Linux: ./infra/scripts/dev.sh
# Or pair local runner with remote UI:
uv run aria open --start
```

---

## Install the Local Runner (Zero-Clone)

The installers are fetched from this public repo, **not** from `aria.dirzaaulia.com`: the web origin is behind Cloudflare Access, which answers unauthenticated `curl`/`irm` with an HTML sign-in page. Each command downloads to a file, refuses anything that is not the script, and only then runs it. `install.sh` and `install.ps1` refuse to run when piped (`curl … | bash`, `irm … | iex`).

```bash
# macOS / Linux
f="$(mktemp)"; if curl -fsSL 'https://raw.githubusercontent.com/dirzaaulia/ARIA/master/apps/web/public/install.sh' -o "$f" && head -n1 "$f" | grep -q '^#!' && ! grep -qi '<html' "$f"; then bash "$f"; else echo 'A.R.I.A.: download failed or is not a shell script; nothing was run.' >&2; fi; rm -f "$f"
```

```powershell
# Windows (PowerShell)
$f = Join-Path $env:TEMP 'aria-install.ps1'; Invoke-WebRequest 'https://raw.githubusercontent.com/dirzaaulia/ARIA/master/apps/web/public/install.ps1' -UseBasicParsing -OutFile $f; if (-not ((Get-Content $f -TotalCount 1) -like '# A.R.I.A.*')) { Remove-Item $f; throw 'A.R.I.A.: download is not the installer script; nothing was run.' }; powershell -NoProfile -ExecutionPolicy Bypass -File $f; Remove-Item $f
```

The same commands are shown (with a Copy button) in the Control Center's local setup wizard, which also offers the 1-click `ARIA-Setup-*.command` / `.cmd` launchers.

---

## Observability (optional, $0)

Mission spans are always stored in the local database. To also ship request, HTTP-client and
SQL traces to any OTLP/HTTP collector (a local Jaeger or Grafana Alloy works, as do free-tier
cloud backends), set `ARIA_OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318/v1/traces`.
Export is off by default and is never enabled in Work Privacy Mode.

## Verification Gates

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
