#!/usr/bin/env bash
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"

export PATH="/opt/homebrew/opt/postgresql@16/bin:/opt/homebrew/bin:/usr/local/opt/postgresql@16/bin:/usr/local/bin:$HOME/.local/bin:$HOME/.agy/bin:$HOME/Library/Android/sdk/platform-tools:$PATH"

echo "Starting A.R.I.A. v2 Local-First Control Plane (macOS/Linux)..."

if command -v pg_isready >/dev/null 2>&1; then
  if ! pg_isready -h 127.0.0.1 >/dev/null 2>&1; then
    echo "WARN: Local PostgreSQL is not responding. If using Homebrew: brew services start postgresql@16"
  fi
fi

(cd "$ROOT_DIR/apps/api" && uv run alembic upgrade head) || echo "WARN: Alembic migration skipped (check local PostgreSQL & Work Privacy Mode DB guard)"

(cd "$ROOT_DIR/apps/api" && uv run uvicorn aria.presentation.main:app --host 127.0.0.1 --port 8765) &
API_PID=$!
(cd "$ROOT_DIR/apps/web" && npm run dev) &
WEB_PID=$!

cleanup() {
  pkill -P "$API_PID" 2>/dev/null || true
  pkill -P "$WEB_PID" 2>/dev/null || true
  kill "$API_PID" "$WEB_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "API -> http://127.0.0.1:8765 | WEB -> http://127.0.0.1:3000"
wait
