#!/usr/bin/env bash
set -euo pipefail
echo "=== A.R.I.A. Zero-Clone Setup (macOS) ==="
# Fetched from the public GitHub repo: aria.dirzaaulia.com is behind Cloudflare Access.
URL="https://raw.githubusercontent.com/dirzaaulia/ARIA/master/apps/web/public/install.sh"
f="$(mktemp)"
trap 'rm -f "$f"' EXIT
curl -fsSL "$URL" -o "$f"
if ! head -n1 "$f" | grep -q '^#!' || grep -qi '<html' "$f"; then
  echo "A.R.I.A.: the download is not the installer script (HTML or empty); nothing was run." >&2
  read -r -p "Press Enter to close this window..."
  exit 1
fi
bash "$f"
echo ""
read -r -p "Setup complete. Press Enter to close this window..."
