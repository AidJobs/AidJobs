#!/usr/bin/env bash
# Install or refresh Caddy + the systemd units for HTTPS on api.aidjobs.co.
# Safe to re-run. Expects AIDJOBS_ROOT (default ~/AidJobs) and that DNS for
# api.aidjobs.co already points at this host before the first certificate.
set -euo pipefail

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
# The crawler is only installed here: lightsail_deploy.sh starts it after the
# website has restarted as role web and is healthy.
AIDJOBS_ROOT="$ROOT" bash "$ROOT/apps/backend/scripts/lightsail_units.sh" install
sudo systemctl enable --now "$SERVICE"
sudo systemctl enable --now caddy
sudo systemctl reload caddy || sudo systemctl restart caddy

echo "HTTPS sync done. Check: curl -fsS https://api.aidjobs.co/api/healthz"
echo "Crawler unit installed, not started by the sync (lightsail_deploy.sh starts it)."
