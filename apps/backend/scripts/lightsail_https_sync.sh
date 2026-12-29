#!/usr/bin/env bash
# Install or refresh Caddy + the systemd units for HTTPS on api.aidjobs.co.
# Safe to re-run. Expects AIDJOBS_ROOT (default ~/AidJobs) and that DNS for
# api.aidjobs.co already points at this host before the first certificate.
#
# Run on its own, it stops the crawler, installs both units, restarts the website,
# checks its health and starts the crawler.
# --install-only (lightsail_deploy.sh and bootstrap-from-repo.sh) only installs the
# units; the caller restarts the website and starts the crawler.
set -euo pipefail

INSTALL_ONLY=0
case "${1:-}" in
  "") ;;
  --install-only) INSTALL_ONLY=1 ;;
  *) echo "usage: lightsail_https_sync.sh [--install-only]" >&2; exit 2 ;;
esac

ROOT="${AIDJOBS_ROOT:-$HOME/AidJobs}"
CADDYFILE_SRC="$ROOT/infra/lightsail/Caddyfile"
UNIT_SRC="$ROOT/infra/lightsail/aidjobs-backend.service"
SERVICE=aidjobs-backend

if [ ! -f "$CADDYFILE_SRC" ] || [ ! -f "$UNIT_SRC" ]; then
  echo "Missing infra/lightsail files under $ROOT (pull main first)" >&2
  exit 1
fi

if ! command -v caddy >/dev/null 2>&1; then
  sudo apt-get update -y
  sudo apt-get install -y debian-keyring debian-archive-keyring apt-transport-https curl
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
    | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
    | sudo tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
  sudo apt-get update -y
  sudo apt-get install -y caddy
fi

sudo cp "$CADDYFILE_SRC" /etc/caddy/Caddyfile
# Both units; existing drop-ins (deploy-env, pgbouncer, an undo) are kept.
if [ "$INSTALL_ONLY" -eq 1 ]; then
  AIDJOBS_ROOT="$ROOT" bash "$ROOT/apps/backend/scripts/lightsail_units.sh" install
  sudo systemctl enable --now "$SERVICE"
fi
sudo systemctl enable --now caddy
sudo systemctl reload caddy || sudo systemctl restart caddy
if [ "$INSTALL_ONLY" -eq 0 ]; then
  AIDJOBS_ROOT="$ROOT" bash "$ROOT/apps/backend/scripts/lightsail_units.sh" apply
fi

echo "HTTPS sync done. Check: curl -fsS https://api.aidjobs.co/api/healthz"
if [ "$INSTALL_ONLY" -eq 1 ]; then
  echo "Units installed; the caller restarts the website and starts the crawler."
fi
