#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
echo "=== A.R.I.A. v2 macOS Setup & Toolchain Verification ==="

if ! command -v brew >/dev/null 2>&1; then
  echo "[!] Homebrew not found. Install from https://brew.sh first."
  exit 1
fi

command -v git >/dev/null 2>&1 || brew install git
command -v uv >/dev/null 2>&1 || brew install uv
command -v node >/dev/null 2>&1 || brew install node

if ! command -v agy >/dev/null 2>&1; then
  echo "[*] Installing official Antigravity CLI (agy)..."
  curl -fsSL https://antigravity.google/cli/install.sh | bash
  export PATH="$HOME/.local/bin:$HOME/.agy/bin:$PATH"
fi

if ! command -v android >/dev/null 2>&1; then
  echo "[*] Note: 'android' CLI not found on PATH (install via Android Studio / developer.android.com if working on Android/KMP)."
fi

if ! command -v tailscale >/dev/null 2>&1; then
  echo "[*] Note: Tailscale not found on PATH. Ensure Tailscale macOS app is running & connected to reach Oracle pgvector (100.82.171.21:5433)."
fi

ENV_FILE="$ROOT_DIR/apps/api/.env"
if [ ! -f "$ENV_FILE" ]; then
  cat > "$ENV_FILE" << 'EOF'
ARIA_DATABASE_URL=postgresql://aria:aria_dev_pgvector_2026@100.82.171.21:5433/aria
ARIA_AGY_APP_DATA_DIR=antigravity-cli
# Optional $0 REST fallback keys:
GEMINI_API_KEY=
GROQ_API_KEY=
OPENROUTER_API_KEY=
EOF
  echo "[+] Created $ENV_FILE (copy your $0 keys from Windows/Oracle if desired)."
fi

echo "[*] Installing Python backend dependencies with uv..."
(cd "$ROOT_DIR/apps/api" && uv sync)

echo "[*] Installing Next.js frontend dependencies..."
(cd "$ROOT_DIR/apps/web" && npm install)

echo "[*] Checking Antigravity CLI login (run 'agy acp --login' if prompted)..."
agy acp --login || true

echo "[*] Running A.R.I.A. Doctor verification..."
(cd "$ROOT_DIR/apps/api" && uv run python -m aria.doctor)

echo "=== Setup Complete! Start A.R.I.A. anytime with: ./infra/scripts/dev.sh ==="
