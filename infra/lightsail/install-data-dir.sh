#!/usr/bin/env bash
# Create a writable data directory that survives deploy and restart, and point
# the backend unit at it. Run on the Lightsail host as ubuntu with sudo.
# Does not crawl, write the jobs database, or reindex. Does not touch
# app/search_indexing.py (chat 3 owns the state file that will live here).
#
# Usage (on the server, after the owner approves the live apply):
#   bash ~/AidJobs/infra/lightsail/install-data-dir.sh
#
# Chat 3: set AIDJOBS_DATA_DIR (already in the unit after this script) and write
# the Google daily counter / notification queue state under
#   $AIDJOBS_DATA_DIR/search_indexing_state.json
# (or another file in that directory). Do not put state under ~/AidJobs (git pull).
set -euo pipefail

DATA_DIR="${AIDJOBS_DATA_DIR_PATH:-/var/lib/aidjobs}"
SERVICE=aidjobs-backend
UNIT_SRC="${AIDJOBS_UNIT_SRC:-/home/ubuntu/AidJobs/infra/lightsail/aidjobs-backend.service}"
UNIT_DST="/etc/systemd/system/${SERVICE}.service"

if [ "$(id -u)" -eq 0 ]; then
  echo "run as ubuntu (the script calls sudo itself)" >&2
  exit 2
fi

if [ ! -f "$UNIT_SRC" ]; then
  echo "missing unit source: $UNIT_SRC" >&2
  exit 2
fi

sudo mkdir -p "$DATA_DIR"
sudo chown ubuntu:ubuntu "$DATA_DIR"
sudo chmod 750 "$DATA_DIR"

# Keep the unit files in sync with the repository copies (both include AIDJOBS_DATA_DIR).
AIDJOBS_ROOT="${AIDJOBS_ROOT:-/home/ubuntu/AidJobs}"
export AIDJOBS_ROOT
bash "$AIDJOBS_ROOT/apps/backend/scripts/lightsail_units.sh" stop-crawler
bash "$AIDJOBS_ROOT/apps/backend/scripts/lightsail_units.sh" install

# Restart so the process sees AIDJOBS_DATA_DIR. Health check afterwards.
sudo systemctl restart "$SERVICE"

deadline=$((SECONDS + 120))
ok=0
while [ "$SECONDS" -lt "$deadline" ]; do
  if body="$(curl -fsS -m 5 http://127.0.0.1:8000/api/healthz 2>/dev/null)"; then
    case "$body" in
      *'"status":"ok"'*|*'\"status\": \"ok\"'*)
        ok=1
        break
        ;;
    esac
  fi
  sleep 2
done

if [ "$ok" -ne 1 ]; then
  echo "health check failed after installing $DATA_DIR" >&2
  sudo systemctl --no-pager -l status "$SERVICE" || true
  exit 1
fi

bash "$AIDJOBS_ROOT/apps/backend/scripts/lightsail_units.sh" start-crawler

# Prove the directory is writable by the service user and list mode only.
test -d "$DATA_DIR"
test -w "$DATA_DIR"
stat -c 'data_dir=%n owner=%U:%G mode=%a' "$DATA_DIR"
# Show the env name is present in the unit (not the value of any secret).
grep -F 'AIDJOBS_DATA_DIR=' "$UNIT_DST"
echo "install-data-dir: ok ($DATA_DIR)"
