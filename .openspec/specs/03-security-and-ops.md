# Spec 03 — Security, Persistence & Operations

## Authentication & Network Safety
- Loopback requests are allowed when `ARIA_API_TOKEN` is unset; remote binds or `X-Forwarded-*` (Tailscale Serve) require `Authorization: Bearer <ARIA_API_TOKEN>` (and `?token=` on `/api/ws/events`).
- `SlidingWindowRateLimiter` protects heavy endpoints (`/turns`, `/voice/synthesize`, `/workspaces/clone`).
- `SecurityHeadersMiddleware` sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: no-referrer`.

## Git & Filesystem Isolation
- `clone_git_repository` uses ephemeral `-c http.extraHeader=Authorization: Basic ...` (no plaintext token in `.git/config`).
- `read_workspace_file` enforces a 2 MB size cap (`413 Payload Too Large`).
- Both `workspace_fs` and `GitWorktreeManager.get_diff_pair` enforce `is_relative_to` path traversal checks (`403 Forbidden`).

## Migrations, Reconciliation & Observability
- Schema managed by Alembic (`apps/api/alembic/versions/0001_initial_schema.py`).
- `MissionService.reconcile_orphaned_missions()` marks stale `RUNNING` missions as `FAILED` on startup.
- `OTelPostgresRecorder` creates real OpenTelemetry spans (`trace_id`, `span_id`) persisted in Postgres JSONB; `GET /health/ready` verifies DB, `pgvector`, and checkpointer readiness.
