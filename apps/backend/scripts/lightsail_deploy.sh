#!/usr/bin/env bash
# Deploy the AidJobs backend on the Lightsail host: fast-forward main, rebuild
# the venv from the lock, restart the website unit, check /api/healthz, then
# start the crawler unit and confirm its scheduler lease.
# Run as ubuntu on the instance (GitHub Actions SSHs here after each relevant
# merge to main). Does not crawl, write the jobs database, or reindex by hand;
# a restart rebuilds in-memory caches the same way a Render redeploy did.
set -euo pipefail

ROOT="${AIDJOBS_ROOT:-$HOME/AidJobs}"
BACKEND="$ROOT/apps/backend"
ENV_FILE="$BACKEND/.env"
DEPLOY_ENV="$BACKEND/.deploy-env"
SERVICE=aidjobs-backend
# Uvicorn listens on loopback:8000 behind Caddy (api.aidjobs.co).
HEALTH_URL="${AIDJOBS_HEALTH_URL:-http://127.0.0.1:8000/api/healthz}"
HEALTH_TIMEOUT_SEC="${AIDJOBS_HEALTH_TIMEOUT_SEC:-120}"

cd "$ROOT"

if [ ! -f "$ENV_FILE" ]; then
  echo "Missing $ENV_FILE" >&2
  exit 1
fi

if [ ! -x "$BACKEND/.venv/bin/python" ]; then
  echo "Missing venv at $BACKEND/.venv (create it before the first deploy)" >&2
  exit 1
fi

# Untracked raw captures are normal; .deploy-env is gitignored. Anything else
# dirty means stop.
dirty="$(git status --porcelain | grep -vE '^\?\? apps/backend/raw-html(/|$)' || true)"
if [ -n "$dirty" ]; then
  echo "Working tree is dirty; refuse to deploy:" >&2
  echo "$dirty" >&2
  exit 1
fi

git fetch origin
git checkout main
git merge --ff-only origin/main

SHA="$(git rev-parse --short HEAD)"
echo "Deploying $SHA"

# shellcheck disable=SC1091
source "$BACKEND/.venv/bin/activate"
bash "$BACKEND/scripts/render_build.sh"

# T1-05 / W-70 / W-72: apply [active] migrations before restart, then check.
# Order matters: check fails closed when the tracking table is absent or active
# work is still pending, so a pre-apply check aborts first-time bootstrap (hit on
# W-72). Apply first (creates tracking + applies pending), then check must be clean.
# Held/ (Gate 8) never applies here. migrate.py reads AIDJOBS_MIGRATE_DB_URL from
# the environment or apps/backend/.env (owner approval to set; direct RDS :5432).
echo "Running migrate apply (skipped if URL unset), then check"
set +e
(cd "$BACKEND" && python scripts/migrate.py apply)
migrate_rc=$?
set -e
if [ "$migrate_rc" -eq 2 ]; then
  echo "AIDJOBS_MIGRATE_DB_URL unset; skipped apply (migrate role / URL not configured)"
elif [ "$migrate_rc" -ne 0 ]; then
  echo "migrate apply failed (exit $migrate_rc)" >&2
  exit "$migrate_rc"
fi
# Post-apply (or URL-unset) integrity: fail deploy if active work remains pending,
# held/manifest mismatch, or checksum drift. Without a URL and with non-empty
# [active], check fails closed (do not ship code that needs DDL without Gate B).
(cd "$BACKEND" && python scripts/migrate.py check)

umask 077
printf 'AIDJOBS_GIT_SHA=%s\n' "$SHA" >"$DEPLOY_ENV"
chmod 600 "$DEPLOY_ENV"

DROP_IN_DIR="/etc/systemd/system/${SERVICE}.service.d"
DROP_IN="$DROP_IN_DIR/deploy-env.conf"
if [ ! -f "$DROP_IN" ] || ! grep -qF "$DEPLOY_ENV" "$DROP_IN" 2>/dev/null; then
  sudo mkdir -p "$DROP_IN_DIR"
  sudo tee "$DROP_IN" >/dev/null <<EOF
[Service]
EnvironmentFile=-$DEPLOY_ENV
EOF
  sudo systemctl daemon-reload
fi

# S-5 order: crawler off, units refreshed, website restarted (an old role all process
# releases the scheduler lease here), website healthy, then the crawler.
CRAWLER_PENDING=1
report_crawler() {
  local rc=$?
  if [ "$rc" -ne 0 ] && [ "$CRAWLER_PENDING" -eq 1 ]; then
    echo "Deploy stopped before the crawler was confirmed; crawling is off or unconfirmed." >&2
    echo "See docs/runbooks/crawler-cutover.md (undo: bash $BACKEND/scripts/lightsail_units.sh undo)" >&2
  fi
}
trap report_crawler EXIT
export AIDJOBS_ROOT="$ROOT"
bash "$BACKEND/scripts/lightsail_units.sh" stop-crawler

# Keep Caddy + the systemd units aligned with infra/lightsail after each pull.
# Always restart the backend afterwards: enable --now does not reload env
# (AIDJOBS_GIT_SHA) when the unit is already running.
if [ -x "$BACKEND/scripts/lightsail_https_sync.sh" ]; then
  bash "$BACKEND/scripts/lightsail_https_sync.sh" --install-only
else
  bash "$BACKEND/scripts/lightsail_units.sh" install
fi
sudo systemctl restart "$SERVICE"

deadline=$((SECONDS + HEALTH_TIMEOUT_SEC))
while true; do
  if body="$(curl -fsS -m 5 "$HEALTH_URL" 2>/dev/null)"; then
    case "$body" in
      *'"status":"ok"'*|*'\"status\": \"ok\"'*)
        echo "Health ok: $body"
        break
        ;;
    esac
  fi
  if [ "$SECONDS" -ge "$deadline" ]; then
    echo "Health check timed out after ${HEALTH_TIMEOUT_SEC}s" >&2
    sudo systemctl --no-pager -l status "$SERVICE" || true
    exit 1
  fi
  sleep 2
done

bash "$BACKEND/scripts/lightsail_units.sh" start-crawler
CRAWLER_PENDING=0
echo "Deployed $SHA"
