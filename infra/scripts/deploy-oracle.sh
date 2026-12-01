#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_DIR"

echo "[*] Pulling latest master in $REPO_DIR..."
git fetch origin
git checkout master
git reset --hard origin/master

echo "[*] Building & starting aria-web + aria-api..."
docker compose -f infra/docker/docker-compose.oracle.yml up -d --build

echo "[*] Waiting for aria-api /health/ready..."
for i in $(seq 1 45); do
  if curl -fsS --max-time 3 "http://127.0.0.1:8765/health/ready" | grep -q '"ready"'; then
    echo ""
    echo "[OK] aria-api is ready!"
    break
  fi
  if [ "$i" -eq 45 ]; then
    echo "[ERR] aria-api did not become ready in time" >&2
    docker logs --tail 40 aria-api >&2 || true
    exit 1
  fi
  sleep 2
done

curl -fsSI --max-time 5 "http://127.0.0.1:3010/" | head -n 1
echo "[OK] Oracle 24/7 stack deployed at commit $(git rev-parse --short HEAD)."
