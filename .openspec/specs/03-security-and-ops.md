# Spec 03 — Security, Authentication, Persistence & Operations

## Authentication & Owner-Only Access Control
- **Bearer Token & Cookie Sessions:** `verify_api_token` enforces `ARIA_API_TOKEN` on remote binds/proxies, supporting `HttpOnly` DB-backed session cookies (`auth_sessions`, default `ARIA_SESSION_TTL_DAYS=30`) and `?token=` / cookie auth on `/api/ws/events`.
- **Owner-Only Passkeys (WebAuthn):** Credential management (`GET/POST /api/auth/passkeys*`, `DELETE /api/auth/passkeys/{cred_id}`) requires `Depends(verify_api_token)` so only an already-authenticated owner can register/manage passkeys. Login enforces `user_verification="required"` and `sign_count` anti-cloning (`webauthn_credentials`).
- **Zero-Click Trusted Proxy:** When `ARIA_CF_ACCESS_TEAM_DOMAIN` & `ARIA_CF_ACCESS_AUD` are set, `cf_access.py` verifies `Cf-Access-Jwt-Assertion` RS256 signatures via Cloudflare JWKS (`PyJWKClient`) + `aud` + `iss` + `email` against `ARIA_TRUSTED_PROXY_EMAILS`. Otherwise `Tailscale-User-Login` is accepted only from loopback or Tailscale CGNAT (`100.64.0.0/10`).
- **Owner-Only `aria open` CLI:** `cli_env.py` stores local tokens in `~/.aria/local.env` (`0600` on POSIX), opens `https://aria.dirzaaulia.com/#local=http://127.0.0.1:8765&token=...` via URL `#fragment` (never sent to remote servers), and masks tokens in stdout.
- `SlidingWindowRateLimiter` protects auth (`/api/auth/session`, `/api/auth/passkeys/login/*`) and heavy endpoints (`/turns`, `/voice/synthesize`, `/workspaces/clone`).
- `SecurityHeadersMiddleware` sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: no-referrer`.

## Git, Filesystem & SSRF Isolation
- `clone_git_repository` uses ephemeral `-c http.extraHeader=Authorization: Basic ...` (no plaintext token in `.git/config`).
- `read_workspace_file` enforces a 2 MB size cap (`413 Payload Too Large`); `workspace_fs` and `GitWorktreeManager.get_diff_pair` enforce `is_relative_to` traversal checks (`403 Forbidden`).
- `web_tools.py` blocks loopback/private/link-local IPs (SSRF protection) and is disabled when `ARIA_WORK_STRICT_LOCAL_ONLY=true`.

## Migrations, Reconciliation & Observability
- Schema managed by Alembic (`0001_initial_schema` through `0005_webauthn_credentials`).
- `MissionService.reconcile_orphaned_missions()` marks stale `RUNNING` missions as `FAILED` on startup.
- `OTelPostgresRecorder` creates real OpenTelemetry spans persisted in Postgres JSONB; `GET /health/ready` verifies DB, `pgvector`, and checkpointer readiness.
