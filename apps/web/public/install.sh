#!/usr/bin/env bash
set -euo pipefail

WEB_URL="${ARIA_WEB_URL:-https://aria.dirzaaulia.com}"
PORT="${ARIA_PORT:-8765}"
MODE_FLAG="--work"
for arg in "$@"; do
  case "$arg" in
    --personal) MODE_FLAG="--personal" ;;
    --strict-offline) MODE_FLAG="--strict-offline" ;;
    --work) MODE_FLAG="--work" ;;
  esac
done

export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$HOME/.cargo/bin:$HOME/.agy/bin:$PATH"

echo "=== A.R.I.A. Zero-Clone Installer ($MODE_FLAG) ==="

if ! command -v uv >/dev/null 2>&1; then
  echo "[*] Installing uv package runner..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
fi

echo "[*] Installing / updating standalone A.R.I.A. CLI..."
uv tool install --upgrade "git+https://github.com/dirzaaulia/ARIA.git#subdirectory=apps/api"

echo "[*] Registering auto-start background service..."
aria service install "$MODE_FLAG" --port "$PORT" --web-url "$WEB_URL"

for _ in $(seq 1 12); do
  curl -sf "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1 && break
  sleep 0.5
done

if ! curl -sf "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1; then
  echo "[*] Starting local A.R.I.A. runner on 127.0.0.1:${PORT}..."
  nohup aria start "$MODE_FLAG" --port "$PORT" --web-url "$WEB_URL" >/dev/null 2>&1 &
  for _ in $(seq 1 20); do
    curl -sf "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1 && break
    sleep 0.5
  done
fi

aria doctor || true

TOKEN=""
if [ -f "$HOME/.aria/local.env" ]; then
  TOKEN="$(grep -E '^ARIA_API_TOKEN=' "$HOME/.aria/local.env" | head -n1 | cut -d= -f2- | tr -d '\"'\''\r')"
fi
PAIR_URL="${WEB_URL%/}/#local=http://127.0.0.1:${PORT}"
if [ -n "$TOKEN" ]; then
  PAIR_URL="${PAIR_URL}&token=${TOKEN}"
fi

echo "[OK] Ready! Opening ${WEB_URL%/}/#local=http://127.0.0.1:${PORT}&token=[REDACTED]"
if command -v open >/dev/null 2>&1; then
  open "$PAIR_URL" >/dev/null 2>&1 || true
elif command -v xdg-open >/dev/null 2>&1; then
  xdg-open "$PAIR_URL" >/dev/null 2>&1 || true
fi
