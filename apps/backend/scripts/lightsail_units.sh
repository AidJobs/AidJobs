#!/usr/bin/env bash
# S-5: the two AidJobs systemd units on the Lightsail host.
#   install        copy both units from infra/lightsail and reload systemd; starts nothing
#   mode           print split, undo or disabled
#   stop-crawler   stop the crawler unit if it is installed
#   start-crawler  start the crawler once the website runs as role web, and confirm its lease
#   apply          crawler off, install, restart the website, check it, start the crawler
#   undo           crawler off, website back to role all (a drop-in; no git change)
#   resume         remove the undo drop-in, website back to role web, crawler on
# Run as ubuntu. Prints no secret. Runbook: docs/runbooks/crawler-cutover.md
set -euo pipefail

ROOT="${AIDJOBS_ROOT:-$HOME/AidJobs}"
BACKEND="$ROOT/apps/backend"
SRC="$ROOT/infra/lightsail"
UNITS="${AIDJOBS_SYSTEMD_DIR:-/etc/systemd/system}"
PROC="${AIDJOBS_PROC_DIR:-/proc}"
WEB=aidjobs-backend
CRAWLER=aidjobs-crawler
UNDO="$UNITS/$WEB.service.d/zz-crawler-undo.conf"
HEALTH_URL="${AIDJOBS_HEALTH_URL:-http://127.0.0.1:8000/api/healthz}"
HEALTH_TIMEOUT_SEC="${AIDJOBS_HEALTH_TIMEOUT_SEC:-120}"
LEASE_TIMEOUT_SEC="${AIDJOBS_LEASE_TIMEOUT_SEC:-90}"
# Role all may wait up to 90 s for the search index before its scheduler starts.
UNDO_LEASE_TIMEOUT_SEC="${AIDJOBS_LEASE_TIMEOUT_SEC:-180}"
POLL_SEC="${AIDJOBS_POLL_SEC:-2}"

say() { echo "units: $*"; }
warn() { echo "units: $*" >&2; }
fail() { warn "$*"; exit 1; }

watch_cli() {
  (cd "$BACKEND" && "$BACKEND/.venv/bin/python" -m app.crawler_watch "$1" "$BACKEND/.env")
}

mode() {
  if [ -f "$UNDO" ]; then
    echo undo
    return
  fi
  local scheduler
  scheduler="$(watch_cli scheduler)" || fail "could not read the scheduler switch in .env"
  case "$scheduler" in
    disabled) echo disabled ;;
    enabled) echo split ;;
    *) fail "unexpected scheduler switch answer" ;;
  esac
}

# One named, non-secret setting of a unit's running process.
running_setting() {
  local pid
  pid="$(systemctl show -p MainPID --value "$1" || true)"
  [ -n "$pid" ] && [ "$pid" != 0 ] || return 0
  { tr '\0' '\n' <"$PROC/$pid/environ"; } 2>/dev/null | sed -n "s/^$2=//p" | head -n 1 || true
}

install_units() {
  local name
  for name in "$WEB" "$CRAWLER"; do
    [ -f "$SRC/$name.service" ] || fail "missing $SRC/$name.service"
  done
  for name in "$WEB" "$CRAWLER"; do
    sudo cp "$SRC/$name.service" "$UNITS/$name.service"
  done
  if [ -f "$UNITS/$WEB.service.d/pgbouncer.conf" ]; then
    sudo mkdir -p "$UNITS/$CRAWLER.service.d"
    sudo cp "$UNITS/$WEB.service.d/pgbouncer.conf" "$UNITS/$CRAWLER.service.d/pgbouncer.conf"
  fi
  sudo systemctl daemon-reload
  say "installed $WEB.service and $CRAWLER.service"
}

crawler_installed() { [ -f "$UNITS/$CRAWLER.service" ]; }

stop_crawler() {
  crawler_installed || return 0
  sudo systemctl stop "$CRAWLER"
  say "$CRAWLER stopped"
}

crawler_off() {
  crawler_installed || return 0
  sudo systemctl disable --now "$CRAWLER"
  sudo systemctl reset-failed "$CRAWLER" 2>/dev/null || true
}

wait_healthy() {
  local deadline body
  deadline=$((SECONDS + HEALTH_TIMEOUT_SEC))
  while true; do
    if body="$(curl -fsS -m 5 "$HEALTH_URL" 2>/dev/null)"; then
      case "$body" in
        *'"status":"ok"'*|*'\"status\": \"ok\"'*) return 0 ;;
      esac
    fi
    [ "$SECONDS" -lt "$deadline" ] || return 1
    sleep "$POLL_SEC"
  done
}

crawler_failed() {
  warn "$1; ${2:-$CRAWLER is still enabled and may restart by itself}. Check: journalctl -u $CRAWLER -n 100. Undo: bash $BACKEND/scripts/lightsail_units.sh undo"
  sudo systemctl --no-pager -l status "$CRAWLER" >&2 || true
  exit 1
}

crawler_mismatch() {
  sudo systemctl --no-pager -l status "$CRAWLER" >&2 || true
  crawler_off
  fail "$1; $CRAWLER stopped and disabled, crawling is off. Undo: bash $BACKEND/scripts/lightsail_units.sh undo"
}

start_crawler() {
  local current role slots web_slots deadline state
  if ! crawler_installed; then
    say "$CRAWLER.service is not installed; nothing to start"
    return 0
  fi
  current="$(mode)"
  case "$current" in
    undo)
      crawler_off
      warn "UNDO STATE: $UNDO is present, so the website runs as role all and $CRAWLER stays off."
      warn "To split again: bash $BACKEND/scripts/lightsail_units.sh resume"
      return 0
      ;;
    disabled)
      crawler_off
      say "AIDJOBS_DISABLE_SCHEDULER=true: $CRAWLER stays installed and off"
      return 0
      ;;
  esac
  systemctl is-active --quiet "$WEB" || fail "$WEB is not active; $CRAWLER not started and crawling is off"
  role="$(running_setting "$WEB" AIDJOBS_PROCESS_ROLE)"
  [ "$role" = web ] || fail "$WEB runs as role '${role:-unset}', not web; $CRAWLER not started and crawling is off"

  sudo systemctl reset-failed "$CRAWLER" 2>/dev/null || true
  sudo systemctl enable "$CRAWLER"
  sudo systemctl restart "$CRAWLER" || crawler_failed "$CRAWLER did not start"
  systemctl is-active --quiet "$CRAWLER" || crawler_failed "$CRAWLER is not active"
  role="$(running_setting "$CRAWLER" AIDJOBS_PROCESS_ROLE)"
  [ -n "$role" ] || systemctl is-active --quiet "$CRAWLER" || crawler_failed "$CRAWLER stopped while starting"
  [ "$role" = crawler ] || crawler_mismatch "$CRAWLER runs as role '${role:-unset}'"
  slots="$(running_setting "$CRAWLER" AIDJOBS_CRAWL_CONCURRENCY)"
  web_slots="$(running_setting "$WEB" AIDJOBS_CRAWL_CONCURRENCY)"
  [ -n "$slots" ] || systemctl is-active --quiet "$CRAWLER" || crawler_failed "$CRAWLER stopped while starting"
  [ -n "$web_slots" ] || systemctl is-active --quiet "$WEB" || crawler_failed "$WEB stopped while starting $CRAWLER" "$CRAWLER is still enabled and may be running"
  [ "$web_slots" = "$slots" ] || crawler_mismatch "the two units run with different AIDJOBS_CRAWL_CONCURRENCY"

  deadline=$((SECONDS + LEASE_TIMEOUT_SEC))
  while true; do
    state="$(watch_cli lease 2>/dev/null || true)"
    [ "$state" = crawler ] && break
    systemctl is-active --quiet "$CRAWLER" || crawler_failed "$CRAWLER stopped before taking the lease"
    if [ "$SECONDS" -ge "$deadline" ]; then
      warn "scheduler lease is '${state:-unknown}', not crawler, after ${LEASE_TIMEOUT_SEC}s."
      warn "$CRAWLER is still enabled and running and may take the lease later. Check: journalctl -u $CRAWLER -n 100. Undo: bash $BACKEND/scripts/lightsail_units.sh undo"
      sudo systemctl --no-pager -l status "$CRAWLER" >&2 || true
      exit 1
    fi
    sleep "$POLL_SEC"
  done
  say "$CRAWLER active and holds the scheduler lease"
}

apply() {
  stop_crawler
  install_units
  sudo systemctl enable "$WEB"
  sudo systemctl restart "$WEB"
  wait_healthy || fail "$WEB did not become healthy; $CRAWLER not started and crawling is off"
  start_crawler
}

undo() {
  [ -f "$SRC/crawler-undo.conf" ] || fail "missing $SRC/crawler-undo.conf"
  crawler_off
  sudo mkdir -p "$(dirname "$UNDO")"
  sudo cp "$SRC/crawler-undo.conf" "$UNDO"
  sudo systemctl daemon-reload
  sudo systemctl restart "$WEB"
  wait_healthy || fail "$WEB did not become healthy after the undo"
  [ "$(running_setting "$WEB" AIDJOBS_PROCESS_ROLE)" = all ] || fail "$WEB is not running as role all"
  local scheduler deadline state
  scheduler="$(watch_cli scheduler)" || fail "could not read the scheduler switch in .env"
  if [ "$scheduler" = disabled ]; then
    say "undone: $CRAWLER off and $WEB runs as role all (scheduler disabled, no lease expected)"
    return 0
  fi
  deadline=$((SECONDS + UNDO_LEASE_TIMEOUT_SEC))
  while true; do
    state="$(watch_cli lease 2>/dev/null || true)"
    [ "$state" = all ] && break
    [ "$SECONDS" -lt "$deadline" ] \
      || fail "$WEB runs as role all but the scheduler lease is '${state:-unknown}' after ${UNDO_LEASE_TIMEOUT_SEC}s; check journalctl -u $WEB -n 100"
    sleep "$POLL_SEC"
  done
  say "undone: $CRAWLER off and $WEB holds the scheduler lease as role all"
}

resume() {
  [ -f "$UNDO" ] || fail "no undo drop-in at $UNDO"
  crawler_installed || fail "$CRAWLER.service is not installed; the undo stays in place"
  stop_crawler
  sudo rm -f "$UNDO"
  sudo systemctl daemon-reload
  sudo systemctl restart "$WEB"
  wait_healthy || fail "$WEB did not become healthy; $CRAWLER not started and crawling is off"
  start_crawler
}

case "${1:-}" in
  install) install_units ;;
  mode) mode ;;
  stop-crawler) stop_crawler ;;
  start-crawler) start_crawler ;;
  apply) apply ;;
  undo) undo ;;
  resume) resume ;;
  *) fail "usage: lightsail_units.sh install|mode|stop-crawler|start-crawler|apply|undo|resume" ;;
esac
