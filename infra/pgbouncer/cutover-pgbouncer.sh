#!/bin/bash
# Points the backend at PgBouncer: backs up the .env, rewrites AIDJOBS_DB_URL's host and port to
# 127.0.0.1:6432 with sslmode=disable (loopback), restarts the backend and checks it. If the check
# fails it restores the backup and restarts again (rollback is automatic).
# Run on the server as ubuntu:   bash cutover-pgbouncer.sh        Prints no secret.
set -uo pipefail

APP=/home/ubuntu/AidJobs/apps/backend
ENVFILE="$APP/.env"
PY="$APP/.venv/bin/python"
TS="$(date -u +%Y%m%dT%H%M%SZ)"
BK="/home/ubuntu/env-backup-before-pgbouncer-$TS"

systemctl is-active --quiet pgbouncer || { echo "ABORT: pgbouncer is not running"; exit 1; }
grep -q 'url_sslmode' "$APP/app/db_config.py" || { echo "ABORT: the running code does not read sslmode from the URL"; exit 1; }
echo "server commit: $(cd /home/ubuntu/AidJobs && git rev-parse --short HEAD)"

install -m 600 "$ENVFILE" "$BK"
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
    sys.exit("ABORT: expected exactly one AIDJOBS_DB_URL line, found %d" % done)
open(path, "w").write("\n".join(lines) + "\n")
print("AIDJOBS_DB_URL rewritten to the local PgBouncer address")
EOF
rc=$?
if [ $rc -ne 0 ]; then install -m 600 "$BK" "$ENVFILE"; echo "ROLLED BACK (edit failed); backup kept: $BK"; exit 1; fi
chmod 600 "$ENVFILE"

sudo systemctl restart aidjobs-backend
ok=0
for i in $(seq 1 15); do
  sleep 8
  c=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/api/db/status)
  echo "db/status attempt $i: $c"
  if [ "$c" = 200 ]; then ok=1; break; fi
done
if [ $ok = 1 ]; then
  # A burst of requests, all of which must succeed.
  bad=0
  for i in $(seq 1 40); do
    c=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/api/db/status)
    [ "$c" = 200 ] || bad=$((bad+1))
  done
  echo "burst of 40: $bad failures"
  [ $bad = 0 ] || ok=0
fi
if [ $ok != 1 ]; then
  install -m 600 "$BK" "$ENVFILE"
  sudo systemctl restart aidjobs-backend
  echo "ROLLED BACK: the previous .env is restored and the backend restarted; backup kept: $BK"
  exit 1
fi
echo "backend: $(systemctl is-active aidjobs-backend)"
echo "error-ish log lines in the last 2 minutes: $(journalctl -u aidjobs-backend --since '2 min ago' --no-pager | grep -c -i -E 'OperationalError|could not|Traceback')"
echo "PgBouncer server connections to the database: $(sudo grep -c -i 'new connection to server' /var/log/postgresql/pgbouncer.log || true) opened so far"
echo "done. Rollback: bash rollback-pgbouncer.sh   (backup: $BK)"
