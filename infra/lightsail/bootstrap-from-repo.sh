#!/usr/bin/env bash
# T1-03 — bootstrap a blank Ubuntu Lightsail host from this repository.
#
# Python install method (chosen for PR1): **uv**
#   - Installs the exact version in apps/backend/.python-version (3.11.9).
#   - Avoids a deadsnakes PPA pin drift; render_build.sh still fail-closes on mismatch.
#   - Spike note: uv's `python install` + `uv venv --python` matches the locked version on
#     Ubuntu 24.04-class images used by Lightsail; re-measure on throwaway prove if needed.
#
# Safe defaults:
#   - Refuse root; require AIDJOBS_BOOTSTRAP_ROLE=throwaway|production
#   - throwaway → loopback-only unit (no api.aidjobs.co Caddy/TLS by default)
#   - Never prints secret values; never opens uvicorn :8000 publicly
#   - Does not create AWS/Lightsail resources; does not crawl/reindex
#   - Does not rewrite lightsail_deploy.sh release semantics (T1-01 out of scope)
#
# Usage (on the host as ubuntu):
#   export AIDJOBS_BOOTSTRAP_ROLE=throwaway
#   bash infra/lightsail/bootstrap-from-repo.sh --prove
#
# Plan: docs/architecture/t1-03-server-rebuild-plan.md §3.1
# Runbook: docs/runbooks/rebuild-server.md
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# When this file lives in a clone, ROOT is the repo root; otherwise operator sets AIDJOBS_ROOT.
DEFAULT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
ROOT="${AIDJOBS_ROOT:-$DEFAULT_ROOT}"
BACKEND="$ROOT/apps/backend"
ROLE="${AIDJOBS_BOOTSTRAP_ROLE:-}"
SWAP_MIB="${AIDJOBS_SWAP_MIB:-2048}"
HEALTH_URL="${AIDJOBS_HEALTH_URL:-http://127.0.0.1:8000/api/healthz}"
HEALTH_TIMEOUT_SEC="${AIDJOBS_HEALTH_TIMEOUT_SEC:-120}"
EXPECTED_SHA="${AIDJOBS_EXPECTED_SHA:-}"
RDS_CA_URL="${AIDJOBS_RDS_CA_URL:-https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem}"
RDS_CA_DST="${AIDJOBS_RDS_CA_DST:-$HOME/aws-rds-global-bundle.pem}"
UV_INSTALL_URL="${AIDJOBS_UV_INSTALL_URL:-https://astral.sh/uv/install.sh}"

DRY_RUN=0
LOOPBACK_ONLY=1
WITH_SWAP=1
WITH_FIREWALL=1
WITH_SSH_HARDEN=1
WITH_PGBOUNCER=0
WITH_DEPLOY=0
WITH_PROVE=0
WITH_OS_PACKAGES=1
WITH_PYTHON=1
WITH_REPO=1
WITH_SETTINGS=1
WITH_DATA_DIR=1
WITH_UNIT=1
I_KNOW_NOT_PROD=0
SKIP_EXISTING_VENV=0

log() { printf 'bootstrap: %s\n' "$*"; }
die() { printf 'bootstrap: ERROR: %s\n' "$*" >&2; exit 1; }
run() {
  if [ "$DRY_RUN" -eq 1 ]; then
    log "dry-run: $*"
    return 0
  fi
  "$@"
}

usage() {
  cat <<'EOF'
Usage: bootstrap-from-repo.sh [options]

Required:
  AIDJOBS_BOOTSTRAP_ROLE=throwaway|production   (env or --role)

Options:
  --role ROLE              throwaway (default path) or production
  --dry-run                Log phases only; change nothing
  --root PATH              Repo root (default: AIDJOBS_ROOT or parent of infra/)
  --expected-sha SHA       Full or short git SHA for prove (default: HEAD)
  --loopback-only          Install unit only; skip Caddy/production TLS (default for throwaway)
  --with-caddy             Allow lightsail_https_sync.sh (needs DNS for api.aidjobs.co)
  --with-pgbouncer         Download RDS CA + install PgBouncer (throwaway needs parameterized host)
  --with-deploy            Call lightsail_deploy.sh (ff main + migrate + restart); prefer after unit
  --prove                  curl loopback /api/healthz; assert status=ok and git_sha
  --skip-swap|--skip-firewall|--skip-ssh-harden
  --skip-os-packages|--skip-python|--skip-repo|--skip-settings|--skip-data-dir|--skip-unit
  --i-know-this-is-not-production
                           Required when ROLE=production, or when hostname looks like live
  -h|--help

Never cat .env. After writing settings: node scripts/env_check.mjs NAME
Ask the owner before creating any Lightsail/AWS resource (throwaway prove is gated).
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --role) ROLE="${2:-}"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    --root) ROOT="${2:-}"; BACKEND="$ROOT/apps/backend"; shift 2 ;;
    --expected-sha) EXPECTED_SHA="${2:-}"; shift 2 ;;
    --loopback-only) LOOPBACK_ONLY=1; shift ;;
    --with-caddy) LOOPBACK_ONLY=0; shift ;;
    --with-pgbouncer) WITH_PGBOUNCER=1; shift ;;
    --with-deploy) WITH_DEPLOY=1; shift ;;
    --prove) WITH_PROVE=1; shift ;;
    --skip-swap) WITH_SWAP=0; shift ;;
    --skip-firewall) WITH_FIREWALL=0; shift ;;
    --skip-ssh-harden) WITH_SSH_HARDEN=0; shift ;;
    --skip-os-packages) WITH_OS_PACKAGES=0; shift ;;
    --skip-python) WITH_PYTHON=0; shift ;;
    --skip-repo) WITH_REPO=0; shift ;;
    --skip-settings) WITH_SETTINGS=0; shift ;;
    --skip-data-dir) WITH_DATA_DIR=0; shift ;;
    --skip-unit) WITH_UNIT=0; shift ;;
    --i-know-this-is-not-production) I_KNOW_NOT_PROD=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown option: $1 (see --help)" ;;
  esac
done

# --- Phase 1: preconditions -------------------------------------------------
phase_preconditions() {
  log "phase 1: preconditions"
  if [ "$(id -u)" -eq 0 ]; then
    die "refuse to run as root; run as ubuntu (script calls sudo)"
  fi
  if [ -z "$ROLE" ]; then
    die "set AIDJOBS_BOOTSTRAP_ROLE=throwaway|production or pass --role"
  fi
  case "$ROLE" in
    throwaway|production) ;;
    *) die "AIDJOBS_BOOTSTRAP_ROLE must be throwaway or production (got: $ROLE)" ;;
  esac
  if [ "$ROLE" = "production" ] && [ "$I_KNOW_NOT_PROD" -ne 1 ]; then
    die "ROLE=production requires --i-know-this-is-not-production (break-glass confirm)"
  fi
  # Heuristic: live instance name / known static IP → refuse accidental bootstrap.
  host_guess="$(hostname -s 2>/dev/null || hostname 2>/dev/null || true)"
  if [ "$host_guess" = "aidjobs-backend" ] && [ "$I_KNOW_NOT_PROD" -ne 1 ]; then
    die "hostname looks like production ($host_guess); pass --i-know-this-is-not-production only with owner approval"
  fi
  if [ "$ROLE" = "throwaway" ]; then
    LOOPBACK_ONLY=1
    log "role=throwaway → loopback-only (no production Caddy/TLS unless you re-run with --with-caddy after DNS ask)"
  fi
  command -v curl >/dev/null 2>&1 || die "curl required"
  command -v sudo >/dev/null 2>&1 || die "sudo required"
  log "role=$ROLE root=$ROOT dry_run=$DRY_RUN loopback_only=$LOOPBACK_ONLY"
}

# --- Phase 2: OS packages ---------------------------------------------------
phase_os_packages() {
  [ "$WITH_OS_PACKAGES" -eq 1 ] || { log "phase 2: OS packages skipped"; return 0; }
  log "phase 2: OS packages (git, curl, CA, build-essential)"
  run sudo DEBIAN_FRONTEND=noninteractive apt-get update -y
  run sudo DEBIAN_FRONTEND=noninteractive apt-get install -y \
    git curl ca-certificates build-essential gnupg
}

# --- Phase 3: Python 3.11.9 via uv ------------------------------------------
phase_python() {
  [ "$WITH_PYTHON" -eq 1 ] || { log "phase 3: Python skipped"; return 0; }
  log "phase 3: Python via uv (pin apps/backend/.python-version)"
  [ -f "$BACKEND/.python-version" ] || die "missing $BACKEND/.python-version"
  wanted="$(tr -d '[:space:]' < "$BACKEND/.python-version")"
  [ -n "$wanted" ] || die "empty .python-version"
  if ! command -v uv >/dev/null 2>&1; then
    log "installing uv"
    run curl -LsSf "$UV_INSTALL_URL" -o /tmp/aidjobs-uv-install.sh
    run sh /tmp/aidjobs-uv-install.sh
    # shellcheck disable=SC1090
    [ -f "$HOME/.local/bin/env" ] && . "$HOME/.local/bin/env" || true
    export PATH="$HOME/.local/bin:$PATH"
  fi
  command -v uv >/dev/null 2>&1 || die "uv not on PATH after install"
  run uv python install "$wanted"
  if [ -x "$BACKEND/.venv/bin/python" ]; then
    running="$("$BACKEND/.venv/bin/python" -c 'import platform; print(platform.python_version())')"
    if [ "$running" = "$wanted" ]; then
      log "existing .venv already on Python $wanted"
      SKIP_EXISTING_VENV=1
    else
      die "existing .venv is Python $running, want $wanted; remove it then re-run"
    fi
  fi
  if [ "$SKIP_EXISTING_VENV" -eq 0 ]; then
    run uv venv --python "$wanted" "$BACKEND/.venv"
  fi
  [ -x "$BACKEND/.venv/bin/python" ] || die "venv python missing"
  log "running render_build.sh (hash-locked pip)"
  # shellcheck disable=SC1091
  if [ "$DRY_RUN" -eq 1 ]; then
    log "dry-run: would activate venv and run render_build.sh"
  else
    # shellcheck disable=SC1091
    source "$BACKEND/.venv/bin/activate"
    bash "$BACKEND/scripts/render_build.sh"
  fi
}

# --- Phase 4: swap ----------------------------------------------------------
phase_swap() {
  [ "$WITH_SWAP" -eq 1 ] || { log "phase 4: swap skipped"; return 0; }
  log "phase 4: swapfile (${SWAP_MIB} MiB) unless already present"
  if [ "$DRY_RUN" -eq 1 ]; then
    log "dry-run: would ensure /swapfile and fstab"
    return 0
  fi
  if swapon --show 2>/dev/null | grep -q .; then
    log "swap already active; leaving as-is"
    swapon --show || true
    return 0
  fi
  if [ -f /swapfile ]; then
    sudo swapon /swapfile || true
    if swapon --show 2>/dev/null | grep -q .; then
      log "enabled existing /swapfile"
      return 0
    fi
  fi
  sudo fallocate -l "${SWAP_MIB}M" /swapfile || sudo dd if=/dev/zero of=/swapfile bs=1M count="$SWAP_MIB" status=none
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  sudo swapon /swapfile
  if ! grep -qE '^/swapfile\b' /etc/fstab 2>/dev/null; then
    echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
  fi
  swapon --show || true
}

# --- Phase 5: firewall (ufw optional; Lightsail console is primary) ---------
phase_firewall() {
  [ "$WITH_FIREWALL" -eq 1 ] || { log "phase 5: firewall skipped"; return 0; }
  log "phase 5: OS firewall baseline (22/80/443 only; never :8000)"
  log "prefer Lightsail Networking rules for 22/80/443 (documented in rebuild-server.md)"
  if [ "$DRY_RUN" -eq 1 ]; then
    log "dry-run: would configure ufw if present"
    return 0
  fi
  if ! command -v ufw >/dev/null 2>&1; then
    log "ufw not installed; documenting Lightsail console rules only"
    return 0
  fi
  # Do not force-enable if ufw is inactive and operator relies on Lightsail only —
  # enabling without console access risk is operator-gated via ROLE confirmations.
  sudo ufw allow OpenSSH >/dev/null 2>&1 || sudo ufw allow 22/tcp >/dev/null 2>&1 || true
  sudo ufw allow 80/tcp >/dev/null 2>&1 || true
  sudo ufw allow 443/tcp >/dev/null 2>&1 || true
  # Deny explicit public uvicorn if a prior rule opened it (best-effort).
  sudo ufw deny 8000/tcp >/dev/null 2>&1 || true
  if [ "$ROLE" = "throwaway" ]; then
    log "throwaway: ufw rules ensured; not forcing ufw --force enable (Lightsail firewall may be enough)"
  else
    log "production: ensure Lightsail Networking allows 22/80/443; review ufw status manually"
  fi
  sudo ufw status verbose || true
}

# --- Phase 6: SSH hardening baseline ----------------------------------------
phase_ssh_harden() {
  [ "$WITH_SSH_HARDEN" -eq 1 ] || { log "phase 6: SSH harden skipped"; return 0; }
  log "phase 6: SSH hardening baseline (only if key login already present)"
  if [ "$DRY_RUN" -eq 1 ]; then
    log "dry-run: would disable PasswordAuthentication/PermitRootLogin when authorized_keys exists"
    return 0
  fi
  auth_keys="${HOME}/.ssh/authorized_keys"
  if [ ! -s "$auth_keys" ]; then
    log "no authorized_keys; refusing to disable password auth (avoid lockout)"
    return 0
  fi
  # Drop-in only; deeper deploy-key/sudoers work is T8-07.
  drop_in="/etc/ssh/sshd_config.d/99-aidjobs-bootstrap.conf"
  sudo tee "$drop_in" >/dev/null <<'EOF'
# AidJobs T1-03 bootstrap baseline. Deeper trust-chain work: T8-07.
PasswordAuthentication no
PermitRootLogin no
EOF
  if command -v sshd >/dev/null 2>&1 && sudo sshd -t 2>/dev/null; then
    sudo systemctl reload ssh 2>/dev/null || sudo systemctl reload sshd 2>/dev/null || true
    log "sshd drop-in installed at $drop_in"
  else
    log "sshd -t failed or unavailable; left drop-in but did not reload (check manually)"
  fi
}

# --- Phase 7: repo ----------------------------------------------------------
phase_repo() {
  [ "$WITH_REPO" -eq 1 ] || { log "phase 7: repo skipped"; return 0; }
  log "phase 7: repository at $ROOT"
  if [ ! -d "$ROOT/.git" ]; then
    die "AIDJOBS_ROOT is not a git clone ($ROOT). Clone the private repo first, then re-run."
  fi
  if [ "$DRY_RUN" -eq 1 ]; then
    log "dry-run: would checkout main at named SHA"
    return 0
  fi
  cd "$ROOT"
  if [ -n "$EXPECTED_SHA" ]; then
    git fetch origin
    git checkout --detach "$EXPECTED_SHA"
    log "detached at $(git rev-parse HEAD)"
  else
    log "using current HEAD $(git rev-parse --short HEAD) (set --expected-sha for prove pinning)"
  fi
}

# --- Phase 8: settings (.env) -----------------------------------------------
phase_settings() {
  [ "$WITH_SETTINGS" -eq 1 ] || { log "phase 8: settings skipped"; return 0; }
  log "phase 8: settings (.env mode 600; never echo contents)"
  env_file="$BACKEND/.env"
  template="$SCRIPT_DIR/env.template"
  if [ -f "$env_file" ]; then
    log ".env already present; leaving untouched (chmod 600 only)"
    run chmod 600 "$env_file"
  else
    if [ -n "${AIDJOBS_ENV_AGE_FILE:-}" ]; then
      log "decrypting age ciphertext into .env (values never printed)"
      run bash "$SCRIPT_DIR/decrypt-env.sh" \
        --identity "${AIDJOBS_AGE_IDENTITY:?set AIDJOBS_AGE_IDENTITY}" \
        --ciphertext "$AIDJOBS_ENV_AGE_FILE" \
        --output "$env_file"
    elif [ -f "$template" ]; then
      log "no .env; copying placeholder template (fill secrets before prove/deploy)"
      if [ "$DRY_RUN" -eq 1 ]; then
        log "dry-run: would install $template → $env_file"
      else
        umask 077
        cp "$template" "$env_file"
        chmod 600 "$env_file"
        if [ "$ROLE" = "throwaway" ]; then
          # Ensure scheduler stays off for drills when using the placeholder file.
          if ! grep -q '^AIDJOBS_DISABLE_SCHEDULER=' "$env_file"; then
            printf '\nAIDJOBS_DISABLE_SCHEDULER=true\n' >>"$env_file"
          fi
        fi
      fi
    else
      die "missing $env_file and $template; install .env via decrypt-env.sh first"
    fi
  fi
  if [ "$DRY_RUN" -eq 0 ] && [ -f "$ROOT/scripts/env_check.mjs" ]; then
    node "$ROOT/scripts/env_check.mjs" AIDJOBS_DB_URL ADMIN_PASSWORD COOKIE_SECRET AIDJOBS_ENV \
      AIDJOBS_DISABLE_SCHEDULER AIDJOBS_DATA_DIR AIDJOBS_MIGRATE_DB_URL || true
  fi
}

# --- Phase 9: data dir ------------------------------------------------------
phase_data_dir() {
  [ "$WITH_DATA_DIR" -eq 1 ] || { log "phase 9: data dir skipped"; return 0; }
  log "phase 9: data directory /var/lib/aidjobs"
  data_dir="${AIDJOBS_DATA_DIR_PATH:-/var/lib/aidjobs}"
  if [ "$DRY_RUN" -eq 1 ]; then
    log "dry-run: would mkdir/chown $data_dir"
    return 0
  fi
  # First boot: create without restart/healthz (install-data-dir.sh restarts the unit).
  sudo mkdir -p "$data_dir"
  sudo chown ubuntu:ubuntu "$data_dir"
  sudo chmod 750 "$data_dir"
  stat -c 'data_dir=%n owner=%U:%G mode=%a' "$data_dir" || true
}

# --- Phase 10: PgBouncer (optional; parameterized for throwaway) ------------
render_throwaway_pgbouncer_ini() {
  # Writes a throwaway ini from AIDJOBS_PGBOUNCER_DB_HOST (required). Never uses the
  # production endpoint unless the operator deliberately sets that host.
  host="${AIDJOBS_PGBOUNCER_DB_HOST:-}"
  [ -n "$host" ] || die "throwaway PgBouncer needs AIDJOBS_PGBOUNCER_DB_HOST (do not default to production RDS)"
  out="${1:-$SCRIPT_DIR/pgbouncer.throwaway.ini}"
  umask 077
  cat >"$out" <<EOF
; Generated by bootstrap-from-repo.sh for ROLE=throwaway. Not for production.
[databases]
aidjobs = host=${host} port=5432 dbname=aidjobs

[pgbouncer]
listen_addr = 127.0.0.1
listen_port = 6432
unix_socket_dir =
auth_type = scram-sha-256
auth_file = /etc/pgbouncer/userlist.txt
pool_mode = session
default_pool_size = 14
reserve_pool_size = 0
max_client_conn = 200
query_wait_timeout = 30
server_idle_timeout = 600
server_lifetime = 3600
server_connect_timeout = 10
server_tls_sslmode = verify-full
server_tls_ca_file = /etc/pgbouncer/rds-global-bundle.pem
client_tls_sslmode = disable
ignore_startup_parameters = extra_float_digits
logfile = /var/log/postgresql/pgbouncer.log
pidfile = /var/run/postgresql/pgbouncer.pid
admin_users =
stats_users =
EOF
  log "wrote parameterized PgBouncer ini (host name only logged: $host) → $out"
  printf '%s\n' "$out"
}

phase_pgbouncer() {
  [ "$WITH_PGBOUNCER" -eq 1 ] || { log "phase 10: PgBouncer skipped (pass --with-pgbouncer)"; return 0; }
  log "phase 10: PgBouncer + RDS CA"
  if [ "$DRY_RUN" -eq 1 ]; then
    log "dry-run: would download RDS CA and run install-pgbouncer.sh"
    return 0
  fi
  if [ ! -s "$RDS_CA_DST" ]; then
    curl -fsSL "$RDS_CA_URL" -o "$RDS_CA_DST"
    chmod 644 "$RDS_CA_DST"
    log "downloaded RDS CA bundle to $RDS_CA_DST (path only)"
  else
    log "RDS CA already present at $RDS_CA_DST"
  fi
  ini_dir="$ROOT/infra/pgbouncer"
  restore_pgbouncer_ini() {
    if [ -f "$ini_dir/pgbouncer.ini.production.bak" ]; then
      mv -f "$ini_dir/pgbouncer.ini.production.bak" "$ini_dir/pgbouncer.ini"
      log "restored repository pgbouncer.ini after install"
    fi
  }
  if [ "$ROLE" = "throwaway" ]; then
    generated="$(render_throwaway_pgbouncer_ini "$ROOT/infra/pgbouncer/pgbouncer.throwaway.ini")"
    # install-pgbouncer.sh expects pgbouncer.ini beside itself — temporarily swap, always restore.
    cp "$ini_dir/pgbouncer.ini" "$ini_dir/pgbouncer.ini.production.bak"
    cp "$generated" "$ini_dir/pgbouncer.ini"
    trap restore_pgbouncer_ini EXIT
    log "using throwaway-parameterized pgbouncer.ini for install (host from AIDJOBS_PGBOUNCER_DB_HOST)"
  fi
  bash "$ini_dir/install-pgbouncer.sh"
  if [ "$ROLE" = "throwaway" ]; then
    restore_pgbouncer_ini
    trap - EXIT
  fi
}
# A throwaway host never crawls, and its website would raise the crawler alarm.
require_throwaway_scheduler_off() {
  [ "$ROLE" = "throwaway" ] && [ "$DRY_RUN" -eq 0 ] && [ -f "$BACKEND/.env" ] || return 0
  local mode
  mode="$(AIDJOBS_ROOT="$ROOT" bash "$BACKEND/scripts/lightsail_units.sh" mode)" \
    || die "could not read the scheduler switch"
  [ "$mode" = disabled ] \
    || die "throwaway needs AIDJOBS_DISABLE_SCHEDULER=true in .env and no undo drop-in (mode: $mode)"
}

# --- Phase 11: Caddy + unit / loopback-only ---------------------------------
phase_unit_or_caddy() {
  [ "$WITH_UNIT" -eq 1 ] || { log "phase 11: unit/Caddy skipped"; return 0; }
  require_throwaway_scheduler_off
  if [ "$LOOPBACK_ONLY" -eq 1 ]; then
    log "phase 11: loopback-only systemd unit (no production Caddy/TLS)"
    if [ "$DRY_RUN" -eq 1 ]; then
      log "dry-run: would install aidjobs-backend.service and aidjobs-crawler.service"
      return 0
    fi
    unit_src="$SCRIPT_DIR/aidjobs-backend.service"
    [ -f "$unit_src" ] || die "missing $unit_src"
    AIDJOBS_ROOT="$ROOT" bash "$BACKEND/scripts/lightsail_units.sh" stop-crawler
    AIDJOBS_ROOT="$ROOT" bash "$BACKEND/scripts/lightsail_units.sh" install
    sudo systemctl enable aidjobs-backend
    # Start only if .env exists; otherwise leave enabled for later.
    if [ -f "$BACKEND/.env" ]; then
      sudo systemctl restart aidjobs-backend || sudo systemctl start aidjobs-backend
    else
      log ".env missing; unit installed but not started"
    fi
  else
    log "phase 11: lightsail_https_sync.sh (Caddy + unit; needs DNS for api.aidjobs.co)"
    run bash "$BACKEND/scripts/lightsail_https_sync.sh" --install-only
  fi
}

# --- Phase 12: deploy once (optional; calls existing script as-is) ----------
phase_deploy() {
  [ "$WITH_DEPLOY" -eq 1 ] || { log "phase 12: deploy skipped (pass --with-deploy)"; return 0; }
  log "phase 12: lightsail_deploy.sh (existing semantics; T1-01 out of scope)"
  require_throwaway_scheduler_off
  if [ "$LOOPBACK_ONLY" -eq 1 ]; then
    log "loopback-only: writing .deploy-env + restart instead of full deploy HTTPS sync"
    if [ "$DRY_RUN" -eq 1 ]; then
      log "dry-run: would write .deploy-env and restart"
      return 0
    fi
    cd "$ROOT"
    sha="$(git rev-parse --short HEAD)"
    umask 077
    printf 'AIDJOBS_GIT_SHA=%s\n' "$sha" >"$BACKEND/.deploy-env"
    chmod 600 "$BACKEND/.deploy-env"
    drop_in_dir="/etc/systemd/system/aidjobs-backend.service.d"
    sudo mkdir -p "$drop_in_dir"
    sudo tee "$drop_in_dir/deploy-env.conf" >/dev/null <<EOF
[Service]
EnvironmentFile=-$BACKEND/.deploy-env
EOF
    sudo systemctl daemon-reload
    sudo systemctl restart aidjobs-backend
    log "loopback first-boot deploy subset done (sha=$sha)"
  else
    run bash "$BACKEND/scripts/lightsail_deploy.sh"
  fi
}

# --- Phase 12b: crawler unit (S-5) ------------------------------------------
# Started only after the website is healthy. A throwaway host never crawls.
phase_crawler() {
  [ "$WITH_UNIT" -eq 1 ] || { log "phase 12b: crawler skipped"; return 0; }
  if [ "$ROLE" = "throwaway" ]; then
    require_throwaway_scheduler_off
    log "phase 12b: throwaway: aidjobs-crawler installed and left off"
    if [ "$DRY_RUN" -eq 0 ]; then
      AIDJOBS_ROOT="$ROOT" bash "$BACKEND/scripts/lightsail_units.sh" stop-crawler
      sudo systemctl disable aidjobs-crawler >/dev/null 2>&1 || true
    fi
    return 0
  fi
  if [ "$WITH_DEPLOY" -eq 1 ] && [ "$LOOPBACK_ONLY" -eq 0 ]; then
    log "phase 12b: crawler already handled by lightsail_deploy.sh"
    return 0
  fi
  log "phase 12b: crawler unit after the website is healthy"
  if [ "$DRY_RUN" -eq 1 ]; then
    log "dry-run: would start aidjobs-crawler unless the scheduler is disabled"
    return 0
  fi
  [ -f "$BACKEND/.env" ] || { log ".env missing; crawler not started"; return 0; }
  if [ "$LOOPBACK_ONLY" -eq 0 ]; then
    # The sync's enable --now keeps an already running website on its old settings.
    AIDJOBS_ROOT="$ROOT" bash "$BACKEND/scripts/lightsail_units.sh" stop-crawler
    sudo systemctl restart aidjobs-backend
  fi
  local deadline=$((SECONDS + HEALTH_TIMEOUT_SEC)) body
  while true; do
    if body="$(curl -fsS -m 5 "$HEALTH_URL" 2>/dev/null)"; then
      case "$body" in
        *'"status":"ok"'*|*'\"status\": \"ok\"'*) break ;;
      esac
    fi
    [ "$SECONDS" -lt "$deadline" ] || die "website not healthy; crawler not started"
    sleep 2
  done
  AIDJOBS_ROOT="$ROOT" bash "$BACKEND/scripts/lightsail_units.sh" start-crawler
}

# --- Phase 13: prove --------------------------------------------------------
phase_prove() {
  [ "$WITH_PROVE" -eq 1 ] || { log "phase 13: prove skipped (pass --prove)"; return 0; }
  log "phase 13: prove $HEALTH_URL"
  if [ "$DRY_RUN" -eq 1 ]; then
    log "dry-run: would curl healthz and match git_sha"
    return 0
  fi
  want="${EXPECTED_SHA:-$(cd "$ROOT" && git rev-parse HEAD)}"
  want_short="$(cd "$ROOT" && git rev-parse --short "$want" 2>/dev/null || echo "$want")"
  deadline=$((SECONDS + HEALTH_TIMEOUT_SEC))
  body=""
  ok=0
  while [ "$SECONDS" -lt "$deadline" ]; do
    if body="$(curl -fsS -m 5 "$HEALTH_URL" 2>/dev/null)"; then
      case "$body" in
        *'"status":"ok"'*|*'\"status\": \"ok\"'*)
          ok=1
          break
          ;;
      esac
    fi
    sleep 2
  done
  [ "$ok" -eq 1 ] || die "healthz did not return status=ok within ${HEALTH_TIMEOUT_SEC}s"
  # Match short or full SHA as returned today (AIDJOBS_GIT_SHA is short in deploy).
  case "$body" in
    *"$want_short"*|*"$want"*)
      log "prove ok: status=ok and git_sha matches ($want_short)"
      ;;
    *)
      die "healthz ok but git_sha mismatch (wanted $want_short); body length ${#body} (not printed if it could carry secrets — printing status-only)"
      ;;
  esac
  # Print body: healthz is non-secret JSON (status, git_sha, search_index).
  printf 'bootstrap: healthz=%s\n' "$body"
}

main() {
  phase_preconditions
  phase_os_packages
  phase_python
  phase_swap
  phase_firewall
  phase_ssh_harden
  phase_repo
  phase_settings
  phase_data_dir
  phase_pgbouncer
  phase_unit_or_caddy
  phase_deploy
  phase_crawler
  phase_prove
  log "done (role=$ROLE). Zero cloud resources are created by this script."
}

main
