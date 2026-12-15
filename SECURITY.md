# Security Policy

## Reporting a vulnerability

Please report privately through GitHub's **Security → Report a vulnerability** form on this
repository. Do not open a public issue, and do not include real tokens or keys in the report.

This is a single-maintainer project, so response is best-effort. Only the latest `master` is
supported.

## Security model

- ARIA is an **owner-only** control plane. It runs agents that can read, write, and execute in
  registered workspaces, so never expose the API without authentication.
- Remote deployments must sit behind Cloudflare Access (or an equivalent identity proxy) with
  no alternative hostname that reaches the origin directly.
- The local runner binds to `127.0.0.1`.
- Secrets live in environment files outside the repository (`~/.aria/local.env`, server env
  files with mode `600`). CI runs CodeQL and gitleaks.
- Free LLM providers may log prompts. Stealth gateways are opt-in
  (`ARIA_ALLOW_UNTRUSTED_STEALTH_MODELS`), and Work Privacy Mode restricts providers further.
