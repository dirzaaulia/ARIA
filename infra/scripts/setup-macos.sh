#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
WORK_MODE=true
for arg in "$@"; do
  case "$arg" in
    --work) WORK_MODE=true ;;
    --personal) WORK_MODE=false ;;
    -h|--help)
      echo "Usage: ./infra/scripts/setup-macos.sh [--work | --personal]"
      echo "  --work      (default) Enforces Work Privacy Mode + 100% local Homebrew postgresql@16 + pgvector"
      echo "  --personal  Enables full $0 Tier A/B discovery mode with local Postgres"
      exit 0
      ;;
  esac
done

export PATH="/opt/homebrew/opt/postgresql@16/bin:/opt/homebrew/bin:/usr/local/opt/postgresql@16/bin:/usr/local/bin:$HOME/.local/bin:$HOME/.agy/bin:$HOME/Library/Android/sdk/platform-tools:$PATH"

echo "=== A.R.I.A. v2 macOS Setup (Native Apple Silicon & Work-Safe Mode=$WORK_MODE) ==="

if ! command -v brew >/dev/null 2>&1; then
  echo "[!] Homebrew not found. Install from https://brew.sh first."
  exit 1
fi

command -v git >/dev/null 2>&1 || brew install git
command -v uv >/dev/null 2>&1 || brew install uv
command -v node >/dev/null 2>&1 || brew install node

echo "[*] Ensuring local Homebrew postgresql@16 + pgvector (zero Docker license required)..."
brew list postgresql@16 >/dev/null 2>&1 || brew install postgresql@16
brew list pgvector >/dev/null 2>&1 || brew install pgvector
brew services start postgresql@16

for _ in $(seq 1 15); do
  if pg_isready -h 127.0.0.1 >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

PG_PORT="${PGPORT:-5432}"
if ! pg_isready -h 127.0.0.1 -p "$PG_PORT" >/dev/null 2>&1 && pg_isready -h 127.0.0.1 -p 5433 >/dev/null 2>&1; then
  PG_PORT="5433"
fi

echo "[*] Provisioning local PostgreSQL role 'aria' and pgvector database on 127.0.0.1:$PG_PORT..."
PG_ADMIN_DB="postgres"
psql -h 127.0.0.1 -p "$PG_PORT" -d "$PG_ADMIN_DB" -tc "SELECT 1 FROM pg_roles WHERE rolname='aria'" | grep -q 1 || \
  psql -h 127.0.0.1 -p "$PG_PORT" -d "$PG_ADMIN_DB" -c "CREATE ROLE aria WITH LOGIN SUPERUSER PASSWORD 'aria_local_dev';"
psql -h 127.0.0.1 -p "$PG_PORT" -d "$PG_ADMIN_DB" -tc "SELECT 1 FROM pg_database WHERE datname='aria'" | grep -q 1 || \
  createdb -h 127.0.0.1 -p "$PG_PORT" -O aria aria
psql -h 127.0.0.1 -p "$PG_PORT" -d aria -c "CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS pgcrypto;"

if ! command -v agy >/dev/null 2>&1; then
  echo "[*] Installing official Antigravity CLI (agy)..."
  curl -fsSL https://antigravity.google/cli/install.sh | bash
  export PATH="$HOME/.local/bin:$HOME/.agy/bin:$PATH"
fi

if ! command -v android >/dev/null 2>&1; then
  echo "[*] Note: 'android' CLI not found on PATH (optional, recommended for Android/KMP Studio tools)."
fi

OLLAMA_URL=""
if command -v ollama >/dev/null 2>&1 || curl -sf --max-time 2 http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
  OLLAMA_URL="http://127.0.0.1:11434/v1"
  echo "[OK] Local Ollama detected -> configuring offline $0 fallback at $OLLAMA_URL"
else
  echo "[*] Tip: Install local offline fallback on Apple Silicon with: brew install ollama && ollama pull qwen2.5-coder:7b"
fi

ENV_FILE="$ROOT_DIR/apps/api/.env"
if [ ! -f "$ENV_FILE" ]; then
  cat > "$ENV_FILE" << EOF
ARIA_DATABASE_URL=postgresql://aria:aria_local_dev@127.0.0.1:${PG_PORT}/aria
ARIA_AGY_APP_DATA_DIR=antigravity-cli
ARIA_WORK_PRIVACY_MODE=${WORK_MODE}
ARIA_ALLOWED_PROVIDERS=gemini,groq,openrouter,sambanova,nvidia,cloudflare,zai,kilo,opencode,nous,llm7,ollama,corporate
ARIA_PROTECTED_GIT_BRANCHES=main,master,develop
ARIA_OLLAMA_BASE_URL=${OLLAMA_URL}
ARIA_OLLAMA_MODELS=qwen2.5-coder:14b,qwen2.5-coder:7b
# Optional company gateway & whitelisted $0 cloud fallback keys:
ARIA_CORPORATE_BASE_URL=
ARIA_CORPORATE_API_KEY=
ARIA_CORPORATE_MODELS=
GROQ_API_KEY=
SAMBANOVA_API_KEY=
CLOUDFLARE_API_TOKEN=
CLOUDFLARE_ACCOUNT_ID=
EOF
  echo "[+] Created local-first $ENV_FILE"
fi

echo "[*] Installing Python backend dependencies & running DB migrations..."
(cd "$ROOT_DIR/apps/api" && uv sync && uv run alembic upgrade head)

echo "[*] Installing Next.js frontend dependencies..."
(cd "$ROOT_DIR/apps/web" && npm install)

echo "[*] Running A.R.I.A. Doctor verification..."
(cd "$ROOT_DIR/apps/api" && uv run python -m aria.doctor)

echo "=== Setup Complete! Start A.R.I.A. anytime with: ./infra/scripts/dev.sh ==="
