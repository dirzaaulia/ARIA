# Oracle VPS 24/7 Deployment & Cloudflare DNS/SSL Guide

## Stack Overview (`$0` Tier)
- **Oracle VPS (`oracle`):** Runs `aria-web` (`:3000` -> `127.0.0.1:3010`), `aria-api` (`:8765` -> `127.0.0.1:8765`), `aria-pgvector`, and `jarvis-caddy` (Let's Encrypt TLS 1.3 reverse proxy).
- **Deploy Script:** `ssh oracle "cd ~/aria && bash infra/scripts/deploy-oracle.sh"` pulls `origin/master`, rebuilds containers, runs `alembic upgrade head`, and polls `/health/ready`.
- **Oracle Environment File:** `/home/ubuntu/aria-api.env` (referenced by `infra/docker/docker-compose.oracle.yml`).

## Cloudflare DNS & Universal SSL Rules (`dirzaaulia.com`)
Cloudflare **Universal SSL Free (`$0`)** covers the apex (`dirzaaulia.com`) and **first-level subdomains** (`*.dirzaaulia.com`), **not** second-level subdomains (`*.*.dirzaaulia.com`).

| Hostname | Cloudflare Proxy | SSL Provider | Notes |
| --- | --- | --- | --- |
| `dirzaaulia.com` | Proxied (Orange) | Cloudflare Universal SSL | Apex site |
| `www.dirzaaulia.com` | Proxied (Orange) | Cloudflare Universal SSL | CNAME -> `dirzaaulia.com` + `301` redirect rule |
| `aria.dirzaaulia.com` | Proxied (Orange) | Cloudflare `Full (strict)` -> Caddy | Protected by Cloudflare Access (`purple-king-67cc.cloudflareaccess.com`) |
| `files.dirzaaulia.com` | Proxied (Orange) | Cloudflare `Full (strict)` -> Caddy | Public `/countries/textures/*` only |
| `edge.fc.dirzaaulia.com` | **DNS Only (Grey)** | Caddy Let's Encrypt (`$0`) | 2nd-level subdomain; must stay DNS Only on Free plan |
| `api.fc.dirzaaulia.com` | **DNS Only (Grey)** | Caddy Let's Encrypt (`$0`) | 2nd-level subdomain; must stay DNS Only on Free plan |

> **Important:** Always keep Cloudflare **SSL/TLS -> Overview** on **Full (strict)** so proxied hostnames communicate over valid HTTPS to Caddy without redirect loops.
