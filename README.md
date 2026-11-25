# A.R.I.A. — Local-First Multi-Agent Engineering Control Plane

Standalone Clean Architecture control plane decoupled from personal web projects.

## Stack
- **Control Center UI (`apps/web`)**: Next.js + React + TypeScript + Tailwind v4 + Monaco Diff Editor + Zustand + TanStack Query
- **Backend API (`apps/api`)**: Python 3.13 + `uv` + FastAPI + LangGraph (`AsyncPostgresSaver`) + `agent-client-protocol` (`agy acp`) + `mcp` + OpenTelemetry
- **Memory & Checkpoints (`infra/postgres`)**: PostgreSQL 17 + `pgvector` + local `FastEmbed` ONNX embeddings (`$0`)

## Quick Start
1. Ensure PostgreSQL + `pgvector` is reachable (Oracle VM Tailscale `100.82.171.21:5433` or `infra/postgres/docker-compose.yml`).
2. Authenticate `agy` once interactively: `agy acp --login`.
3. Start backend & frontend:
   - Windows: `./infra/scripts/dev.ps1`
   - macOS/Linux: `./infra/scripts/dev.sh`
4. Optional remote access over Tailscale HTTPS: `./infra/scripts/tailscale-serve.ps1`
