# Authentication & Security Model (Owner-Only)

A.R.I.A. supports four complementary, strictly owner-only authentication layers:

## 1. Zero-Click Trusted Proxy (Cloudflare Access JWT / Tailscale CGNAT)
- **Cloudflare Access (`ARIA_CF_ACCESS_TEAM_DOMAIN` + `ARIA_CF_ACCESS_AUD`):**
  - `cf_access.py` verifies `Cf-Access-Jwt-Assertion` RS256 signatures against Cloudflare's JWKS (`PyJWKClient`), validates `aud`, `iss`, expiration, and checks `email` against `ARIA_TRUSTED_PROXY_EMAILS`.
  - Spoofed `Cf-Access-Jwt-Assertion` or `Tailscale-User-Login` headers are rejected (`authenticated: false`).
- **Tailscale Private Network:** When Cloudflare Access vars are unset, `Tailscale-User-Login` is accepted **only** if the peer IP is loopback or inside Tailscale CGNAT (`100.64.0.0/10`).

## 2. Owner-Only WebAuthn Passkeys (Windows Hello / TouchID / FaceID)
- Registration (`POST /api/auth/passkeys/register/*`), listing (`GET /api/auth/passkeys`), and deletion (`DELETE /api/auth/passkeys/{cred_id}`) require `Depends(verify_api_token)` — unauthenticated users receive `401 Unauthorized` and cannot register passkeys.
- Passkey login enforces `user_verification="required"`, `sign_count` anti-cloning checks, and `10/60s` sliding-window rate limiting, issuing a 30-day DB-backed `HttpOnly` cookie (`auth_sessions`).

## 3. Owner-Only `aria open` CLI (Local Runner Auto-Pairing)
- Reads or generates a local-only token in `~/.aria/local.env` (`0600` on POSIX).
- `uv run aria open --start` starts the local runner (`--work`, `--strict-offline`, or `--personal`) and opens `https://aria.dirzaaulia.com/#local=http://127.0.0.1:8765&token=...` via URL `#fragment` (never transmitted to remote servers; masked as `[REDACTED]` in stdout).

## 4. Bearer Token + 30-Day Session Cookie
- `POST /api/auth/session` exchanges `ARIA_API_TOKEN` for an `HttpOnly`, `SameSite=Lax` cookie (`ARIA_SESSION_TTL_DAYS=30`) stored as SHA-256 hash in PostgreSQL.

## Work Privacy, DLP & SSRF Guards
- `dlp.py` & `work_privacy.py` redact secrets and block non-approved providers/branches in `--work` / `--strict-offline` modes.
- `web_tools.py` rejects loopback/private/link-local IPs (`SSRF`) and is completely disabled when `ARIA_WORK_STRICT_LOCAL_ONLY=true`.
