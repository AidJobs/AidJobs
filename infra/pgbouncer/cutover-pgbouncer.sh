#!/bin/bash
# Points the backend at PgBouncer: backs up the .env, rewrites AIDJOBS_DB_URL's host and port to
# 127.0.0.1:6432 with sslmode=disable (loopback), restarts the backend and checks that it works
# AND that it really connects through PgBouncer. If any check fails it restores the backup,
# restarts the backend again and waits for it to be healthy (rollback is automatic).
# Run on the server as ubuntu:   bash cutover-pgbouncer.sh        Prints no secret.
set -uo pipefail

APP=/home/ubuntu/AidJobs/apps/backend
ENVFILE="$APP/.env"
PY="$APP/.venv/bin/python"
PBLOG=/var/log/postgresql/pgbouncer.log
TS="$(date -u +%Y%m%dT%H%M%SZ)"
BK="/home/ubuntu/env-backup-before-pgbouncer-$TS"

wait_healthy() {  # waits up to about 2 minutes for /api/db/status to answer 200
  local i c
  for i in $(seq 1 15); do
    sleep 8
    c=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/api/db/status)
    echo "db/status attempt $i: $c"
    [ "$c" = 200 ] && return 0
  done
  return 1
}

export AIDJOBS_ROOT=/home/ubuntu/AidJobs

roll_back() {
  echo "ROLLING BACK: $1"
  bash "$APP/scripts/lightsail_units.sh" stop-crawler || true
  install -m 600 "$BK" "$ENVFILE"
  sudo systemctl restart aidjobs-backend
  if wait_healthy; then
    bash "$APP/scripts/lightsail_units.sh" start-crawler || echo "the crawler did not start again"
    echo "ROLLED BACK: the previous .env is restored and the backend is healthy again; backup kept: $BK"
  else
    echo "ROLLED BACK but the backend is NOT healthy: check journalctl -u aidjobs-backend"
  fi
  exit 1
}

systemctl is-active --quiet pgbouncer || { echo "ABORT: pgbouncer is not running"; exit 1; }
grep -q 'url_sslmode' "$APP/app/db_config.py" || { echo "ABORT: the running code does not read sslmode from the URL"; exit 1; }
if grep -E -q '^\s*AIDJOBS_DB_URL\s*=.*@127\.0\.0\.1:6432' "$ENVFILE"; then
  echo "ABORT: the .env already points at PgBouncer (nothing to do; the rollback backup is kept)"; exit 1
fi
echo "server commit: $(cd /home/ubuntu/AidJobs && git rev-parse --short HEAD)"

install -m 600 "$ENVFILE" "$BK" || { echo "ABORT: could not back up the .env"; exit 1; }
bash "$APP/scripts/lightsail_units.sh" stop-crawler || { echo "ABORT: could not stop the crawler"; exit 1; }
"$PY" - "$ENVFILE" <<'EOF'
import re, sys
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

path = sys.argv[1]
lines = open(path).read().splitlines()
done = 0
for i, line in enumerate(lines):
    m = re.match(r"^(\s*AIDJOBS_DB_URL\s*=\s*)(['\"]?)(.*?)(['\"]?)\s*$", line)
    if not m:
        continue
    prefix, q1, value, q2 = m.groups()
    s = urlsplit(value)
    userinfo = s.netloc.rsplit("@", 1)[0] + "@" if "@" in s.netloc else ""
    query = [(k, v) for k, v in parse_qsl(s.query, keep_blank_values=True) if k != "sslmode"]
    query.append(("sslmode", "disable"))
    lines[i] = prefix + q1 + urlunsplit((s.scheme, userinfo + "127.0.0.1:6432", s.path, urlencode(query), s.fragment)) + q2
    done += 1
if done != 1:
    sys.exit("expected exactly one AIDJOBS_DB_URL line, found %d" % done)
open(path, "w").write("\n".join(lines) + "\n")
print("AIDJOBS_DB_URL rewritten to the local PgBouncer address")
EOF
[ $? -eq 0 ] || roll_back "the .env edit failed"
chmod 600 "$ENVFILE"

LOGINS_BEFORE=$(sudo grep -c 'login attempt' "$PBLOG" || true)
sudo systemctl restart aidjobs-backend || roll_back "the backend restart failed"
wait_healthy || roll_back "the backend did not become healthy"

# /api/db/status is cached for 30 s, so wait that long and ask again before counting logins.
sleep 31
curl -s -o /dev/null http://127.0.0.1:8000/api/db/status
LOGINS_AFTER=$(sudo grep -c 'login attempt' "$PBLOG" || true)
echo "PgBouncer client logins: $LOGINS_BEFORE before, $LOGINS_AFTER after"
[ "${LOGINS_AFTER:-0}" -gt "${LOGINS_BEFORE:-0}" ] || roll_back "the backend is not connecting through PgBouncer"
[ "$(systemctl is-active aidjobs-backend)" = active ] || roll_back "the backend is not active"
ERRS=$(journalctl -u aidjobs-backend --since '2 min ago' --no-pager | grep -c -i -E 'OperationalError|could not connect|Traceback')
echo "error-ish log lines in the last 2 minutes: $ERRS"
[ "$ERRS" = 0 ] || roll_back "errors in the backend log"
bash "$APP/scripts/lightsail_units.sh" start-crawler || roll_back "the crawler did not start"
echo "done: the backend uses PgBouncer. Rollback: bash rollback-pgbouncer.sh   (backup: $BK)"
