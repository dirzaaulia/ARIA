# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Typed API contract: Pydantic response models, OpenAPI export and generated TypeScript types,
  with a CI job that fails when the committed contract is stale.
- Security headers (HSTS, CSP report-only, Permissions-Policy) on the web app.
- Optional OTLP trace export (FastAPI, httpx, SQLAlchemy); off by default.
- axe accessibility checks and CSP-violation checks in the Playwright smoke test.
- CI builds and boots both production Docker images.

### Changed
- Web image is a multi-stage Next.js standalone build (1.57 GB to 325 MB).
- Runtime upgrades: Next 16, Node 26 LTS, Python 3.14.
- Backend is `ruff format`-clean and checked with the `S`, `ASYNC` and `RUF` rule sets.
- Compose services run with log rotation, `no-new-privileges` and all capabilities dropped.
- Secondary text colour raised to meet WCAG AA contrast.

## [0.1.0] - 2026-12-15

First tagged release.

### Added
- Conversation and mission control plane with isolated git worktrees, diff and merge.
- Antigravity ACP and native tool-calling engines over $0 LLM providers.
- Hybrid memory on pgvector, owner-only auth (Cloudflare Access, passkeys), local runner.
- CI with coverage gate and Playwright smoke test, CodeQL, gitleaks, Dependabot.
- Deploy healthchecks with automatic rollback.

### Security
- Installers download to a file and validate before running; no blind `curl | bash`.
- Stealth model gateways are disabled unless explicitly enabled.
- The API no longer rewrites server-managed env files when saving a GitHub token.
