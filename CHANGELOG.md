# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow
[Semantic Versioning](https://semver.org/).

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
