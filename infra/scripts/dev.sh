#!/usr/bin/env bash
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"

echo "Starting A.R.I.A. v2 Local-First Control Plane (macOS/Linux)..."
(cd "$ROOT_DIR/apps/api" && uv run alembic upgrade head) || echo "WARN: Alembic migration skipped (ensure PostgreSQL is running)"

(cd "$ROOT_DIR/apps/api" && uv run uvicorn aria.presentation.main:app --host 127.0.0.1 --port 8765) &
API_PID=$!
(cd "$ROOT_DIR/apps/web" && npm run dev) &
WEB_PID=$!

trap 'kill $API_PID $WEB_PID 2>/dev/null || true' EXIT INT TERM
echo "API -> http://127.0.0.1:8765 | WEB -> http://127.0.0.1:3000"
wait
