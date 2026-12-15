#!/usr/bin/env bash
# Deploy master to the Oracle VPS with health gating and automatic rollback.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
COMPOSE=(docker compose -f infra/docker/docker-compose.oracle.yml)
SERVICES=(aria-api aria-web)
WAIT_SECONDS="${ARIA_DEPLOY_WAIT_SECONDS:-180}"
declare -A PREV_NAME

snapshot_images() {
  local s id
  for s in "${SERVICES[@]}"; do
    id="$(docker inspect -f '{{.Image}}' "$s" 2>/dev/null || true)"
    [ -n "$id" ] || continue
    PREV_NAME[$s]="$(docker inspect -f '{{.Config.Image}}' "$s")"
    # The running image can be gone (pruned or rebuilt); then snapshot the container.
    docker tag "$id" "$s:rollback" 2>/dev/null || docker commit "$s" "$s:rollback" >/dev/null
  done
}

start_stack() {
  "${COMPOSE[@]}" up -d --wait --wait-timeout "$WAIT_SECONDS" "$@"
}

rollback() {
  local s
  for s in "${SERVICES[@]}"; do
    if [ -z "${PREV_NAME[$s]:-}" ]; then
      echo "[ERR] No previous $s image; cannot roll back." >&2
      return 1
    fi
    docker tag "$s:rollback" "${PREV_NAME[$s]}"
  done
  # Migrations must stay additive: the previous code runs on the newer schema.
  ARIA_SKIP_MIGRATIONS=1 start_stack --no-build --force-recreate
}

main() {
  cd "$REPO_DIR"
  echo "[*] Pulling latest master in $REPO_DIR..."
  git fetch origin
  git checkout master
  git reset --hard origin/master

  snapshot_images

  echo "[*] Building aria-web + aria-api..."
  "${COMPOSE[@]}" build # a failed build leaves the running stack untouched

  echo "[*] Starting stack and waiting for healthchecks..."
  if start_stack; then
    echo "[OK] Oracle 24/7 stack deployed at commit $(git rev-parse --short HEAD)."
    return 0
  fi

  echo "[ERR] New containers are not healthy." >&2
  docker logs --tail 40 aria-api >&2 || true
  docker logs --tail 20 aria-web >&2 || true
  echo "[*] Rolling back to the previous images..." >&2
  if rollback; then
    echo "[OK] Rolled back. The new commit is NOT deployed." >&2
  else
    echo "[ERR] Rollback failed; manual intervention required." >&2
  fi
  return 1
}

# Parsed as a whole before running, so 'git reset' may safely replace this file.
main "$@"
exit
