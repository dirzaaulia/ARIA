#!/usr/bin/env bash
set -euo pipefail

API_URL="http://127.0.0.1:8765"
TOKEN="${ARIA_API_TOKEN:-}"
PROFILE_ID=""
APP_DIRS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --api-url) API_URL="$2"; shift 2 ;;
    --token) TOKEN="$2"; shift 2 ;;
    --profile-id) PROFILE_ID="$2"; shift 2 ;;
    --app-data-dir) APP_DIRS+=("$2"); shift 2 ;;
    -h|--help)
      echo "Usage: ./infra/scripts/login-agy-profiles.sh [--profile-id ID] [--app-data-dir DIR] [--token TOKEN]"
      exit 0
      ;;
    *) echo "Unknown argument: $1" >&2; exit 1 ;;
  esac
done

export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$HOME/.agy/bin:$PATH"

AGY_BIN="$(command -v agy || true)"
for candidate in "$HOME/.local/bin/agy" "$HOME/.agy/bin/agy" "/opt/homebrew/bin/agy" "/usr/local/bin/agy"; do
  if [[ -z "$AGY_BIN" && -x "$candidate" ]]; then
    AGY_BIN="$candidate"
  fi
done
if [[ -z "$AGY_BIN" ]]; then
  echo "Official 'agy' CLI binary not found on PATH or standard macOS/Linux directories." >&2
  exit 1
fi

TARGETS=()
if [[ ${#APP_DIRS[@]} -gt 0 ]]; then
  for d in "${APP_DIRS[@]}"; do
    TARGETS+=("custom|$d|$d")
  done
else
  CURL_ARGS=(-sf)
  if [[ -n "$TOKEN" ]]; then
    CURL_ARGS+=(-H "Authorization: Bearer $TOKEN")
  fi
  JSON_PAYLOAD="$(curl "${CURL_ARGS[@]}" "$API_URL/api/agents/fleet/acp-profiles")"
  while IFS= read -r line; do
    [[ -n "$line" ]] && TARGETS+=("$line")
  done < <(
    JSON_INPUT="$JSON_PAYLOAD" TARGET_PID="$PROFILE_ID" python3 - << 'PY'
import json, os
profiles = json.loads(os.environ["JSON_INPUT"])
wanted = os.environ.get("TARGET_PID", "").strip()
for p in profiles:
    if p.get("app_data_dir") == "antigravity-cli":
        continue
    if wanted and p.get("id") != wanted:
        continue
    print(f"{p.get('tier', 'pro')}|{p.get('label', p.get('id'))}|{p.get('app_data_dir')}")
PY
  )
fi

if [[ ${#TARGETS[@]} -eq 0 ]]; then
  echo "No custom ACP profiles found to authenticate."
  exit 0
fi

for entry in "${TARGETS[@]}"; do
  IFS='|' read -r tier label app_dir <<< "$entry"
  echo ""
  echo "=== Logging in [$(echo "$tier" | tr '[:lower:]' '[:upper:]')] $label (--app-data-dir=$app_dir) ==="
  "$AGY_BIN" acp "--app-data-dir=$app_dir" --login
done

echo ""
echo "All selected Antigravity profiles processed. Hit Reset in the switcher if any profile needed re-auth."
