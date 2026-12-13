#!/usr/bin/env bash
# AidJobs: switch the backend from Supabase to the Lightsail database (plan step 5).
# HISTORICAL: run once on 13 December 2026; never rerun (it would drop the live database).
# It writes the old variable name SUPABASE_DB_URL; the application now reads AIDJOBS_DB_URL.
# Plan: docs/architecture/supabase-to-aws-migration-plan.md. Runs ON THE LIGHTSAIL SERVER.
#
#   bash ~/aws-cutover.sh <database endpoint>
#
# Needs: ~/aws-db-copy.sh and ~/.aws-db-copy-secrets (see that script), the backend running.
# What it does, in order (revised after the independent review of 13 December 2026):
#   0. checks the preconditions (and refuses a second run unless CUTOVER_RERUN=yes);
#   1. copies the current .env to a mode-600 backup (checked);
#   2. turns the crawl scheduler off (temporary AIDJOBS_DISABLE_SCHEDULER=true), restarts the
#      backend, and only then records what the live site answers (totals and first 20 ids of
#      fixed searches), so nothing can write between that record and the final copy;
#   3. stops the backend;
#   4. runs aws-db-copy.sh for the real database `aidjobs` (final dump of Supabase, restore,
#      grants, row-count comparison, write test); only its exit code counts; a copy of the
#      dump is kept, mode 600, as ~/aidjobs-pre-cutover-<time>.dump;
#   5. clears crawl locks (they belong to the process just stopped);
#   6. replaces the SUPABASE_DB_URL line of .env with the new URL (and sets PGSSLMODE=require);
#      the file is never read to the screen, only counted;
#   7. starts the backend and waits for it;
#   8. checks /api/healthz, /api/db/status, that the fixed searches answer exactly as before
#      and that a job page opens; then removes the scheduler switch and restarts.
# Any failure after step 1 puts the old .env back, RESTARTS the backend (so it reads it again),
# and checks that .env is byte-identical to the backup.
set -uo pipefail
umask 077

ENDPOINT="${1:?usage: aws-cutover.sh <database endpoint>}"
APPDIR=/home/ubuntu/AidJobs/apps/backend
ENVF="$APPDIR/.env"
NEWENV="$HOME/.aidjobs-aws-aidjobs.env"
PSQL=/usr/lib/postgresql/17/bin/psql
TS="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP="$HOME/env-backup-before-aws-$TS"
LOG="$HOME/aws-cutover-$TS.log"
exec > >(tee -a "$LOG") 2>&1
echo "=== aws-cutover $TS ==="

wait_up() { # wait_up : wait up to 3 minutes for /api/healthz
  local i
  for i in $(seq 1 60); do
    sleep 3
    if curl -s -m 3 localhost:8000/api/healthz | grep -q '"status":"ok"'; then echo "up after $((i*3))s"; return 0; fi
  done
  return 1
}

ENV_CHANGED=0
rollback() {
  echo
  echo "!!! ROLLBACK: $1"
  if [ "$ENV_CHANGED" = 1 ] && [ -s "$BACKUP" ]; then
    cp "$BACKUP" "$ENVF" && chmod 600 "$ENVF" && echo "old .env restored"
    if cmp -s "$BACKUP" "$ENVF"; then echo ".env is byte-identical to the backup"; else echo "WARNING: .env differs from the backup"; fi
  fi
  # restart, not start: a running process would keep the environment it was started with
  sudo systemctl restart aidjobs-backend
  if wait_up; then echo "backend restarted on its previous .env"; else echo "WARNING: the backend did not answer after the rollback restart"; fi
  echo "RESULT: ROLLED BACK (log $LOG)"
  exit 1
}

env_edit() { # env_edit <set-scheduler-off|scheduler-on> : edit .env atomically, print counts only
  python3 - "$ENVF" "$1" <<'PY'
import os, sys
envf, action = sys.argv[1], sys.argv[2]
mode = os.stat(envf).st_mode & 0o777
lines = open(envf, encoding="utf-8").read().splitlines()
keep = [l for l in lines if l.strip() != "AIDJOBS_DISABLE_SCHEDULER=true"]
if action == "scheduler-off":
    keep.append("AIDJOBS_DISABLE_SCHEDULER=true")
tmp = envf + ".new"
open(tmp, "w", encoding="utf-8").write("\n".join(keep) + "\n")
os.chmod(tmp, mode)
os.replace(tmp, envf)
print("%s: scheduler switch lines before %d, now %d" % (action, len(lines) - len([l for l in lines if l.strip() != "AIDJOBS_DISABLE_SCHEDULER=true"]), 1 if action == "scheduler-off" else 0))
PY
}

snapshot() { # snapshot <file> : totals and first ids of fixed searches, as JSON
  python3 - "$1" <<'PY'
import json, sys, time, urllib.parse, urllib.request
qs = ["", "health", "finance", "kenya", "logistics", "data analyst", "programme manager"]
out = {}
for q in qs:
    u = "http://127.0.0.1:8000/api/search/query?q=%s&size=20" % urllib.parse.quote(q)
    d = json.load(urllib.request.urlopen(u, timeout=60))["data"]
    out[q] = [d["total"], [str(i.get("id") or i.get("job_id")) for i in d["items"]]]
    time.sleep(0.5)
json.dump(out, open(sys.argv[1], "w"))
print("recorded %d searches" % len(out))
PY
}

echo "--- 0. Preconditions"
[ -f "$HOME/aws-db-copy.sh" ] && [ -f "$HOME/.aws-db-copy-secrets" ] && [ -f "$ENVF" ] || { echo "FAIL: a needed file is missing"; exit 2; }
systemctl is-active --quiet aidjobs-backend || { echo "FAIL: the backend is not running"; exit 2; }
curl -s -m 5 localhost:8000/api/healthz | grep -q '"status":"ok"' || { echo "FAIL: /api/healthz is not ok"; exit 2; }
(
  . "$HOME/.aws-db-copy-secrets"
  EXISTS="$(PGPASSWORD="$MASTER_PW" "$PSQL" -X -tA "host=$ENDPOINT port=5432 user=dbmasteruser dbname=postgres sslmode=require" -c "select 1 from pg_database where datname='aidjobs'")" || exit 3
  if [ -n "$EXISTS" ] && [ "${CUTOVER_RERUN:-}" != yes ]; then
    echo "FAIL: the database aidjobs already exists. If an earlier run of this script rolled back and nothing was written to it, rerun with CUTOVER_RERUN=yes. If the move already succeeded, do NOT rerun: it would drop the crawls written since."
    exit 4
  fi
  exit 0
)
PRE=$?
[ "$PRE" = 0 ] || { [ "$PRE" = 3 ] && echo "FAIL: could not reach the new database"; exit 2; }

echo "--- 1. Backup of .env"
cp "$ENVF" "$BACKUP" && chmod 600 "$BACKUP" && [ -s "$BACKUP" ] || { echo "FAIL: could not back up .env"; exit 2; }
echo "saved $BACKUP (not printed)"

echo "--- 2. Crawl scheduler off, restart, record the live answers"
ENV_CHANGED=1
env_edit scheduler-off || rollback "could not edit .env"
sudo systemctl restart aidjobs-backend || rollback "could not restart the backend"
wait_up || rollback "the backend did not come up with the scheduler off"
sleep 5
snapshot "$HOME/cutover-before.json" || rollback "could not record the searches"

echo "--- 3. Stop the backend"
sudo systemctl stop aidjobs-backend || rollback "could not stop the backend"
sleep 2

echo "--- 4. Final copy into the real database"
RESET_FINAL=yes KEEP_DUMP="$HOME/aidjobs-pre-cutover-$TS.dump" bash "$HOME/aws-db-copy.sh" "$ENDPOINT" aidjobs --personal-tables
COPY_RC=$?
sleep 2
[ "$COPY_RC" = 0 ] || rollback "the copy did not end with RESULT: OK (exit $COPY_RC)"

echo "--- 5. Clear crawl locks left by the stopped process"
. "$HOME/.aws-db-copy-secrets"
PGPASSWORD="$MASTER_PW" "$PSQL" -X -tA -v ON_ERROR_STOP=1 \
  "host=$ENDPOINT port=5432 user=dbmasteruser dbname=aidjobs sslmode=require" \
  -c "delete from public.crawl_locks" || rollback "could not clear crawl locks"
unset MASTER_PW SRC_PW

echo "--- 6. Point the backend at the new database"
python3 - "$ENVF" "$NEWENV" <<'PY' || rollback "could not edit .env"
import os, re, sys
envf, newf = sys.argv[1], sys.argv[2]
new = [l for l in open(newf, encoding="utf-8").read().splitlines() if l.startswith("SUPABASE_DB_URL=")]
assert len(new) == 1, "new URL line not found"
mode = os.stat(envf).st_mode & 0o777
out, replaced, ssl = [], 0, False
for line in open(envf, encoding="utf-8").read().splitlines():
    if re.match(r"\s*SUPABASE_DB_URL\s*=", line):
        if not replaced:
            out.append(new[0])
        replaced += 1
        continue
    if re.match(r"\s*PGSSLMODE\s*=", line):
        ssl = True
        out.append("PGSSLMODE=require")
        continue
    out.append(line)
if not replaced:
    out.append(new[0])
if not ssl:
    out.append("PGSSLMODE=require")
tmp = envf + ".new"
open(tmp, "w", encoding="utf-8").write("\n".join(out) + "\n")
os.chmod(tmp, mode)
os.replace(tmp, envf)
print("SUPABASE_DB_URL lines replaced: %d (added if none); PGSSLMODE=require set" % replaced)
PY

echo "--- 7. Start the backend"
sudo systemctl start aidjobs-backend || rollback "could not start the backend"
wait_up || rollback "the backend did not come up within 3 minutes"
sleep 5

echo "--- 8. Checks"
curl -s -m 10 localhost:8000/api/db/status | grep -q '"ok":true' && echo "db status ok" || rollback "/api/db/status is not ok"
snapshot "$HOME/cutover-after.json" || rollback "could not query the backend after the switch"
python3 - <<'PY' || rollback "searches differ from before the switch"
import json, os
h = os.path.expanduser("~")
a, b = json.load(open(h + "/cutover-before.json")), json.load(open(h + "/cutover-after.json"))
bad = [q for q in a if a[q] != b[q]]
for q in a:
    print(("SAME " if q not in bad else "DIFF ") + repr(q), "total before=%s after=%s" % (a[q][0], b[q][0]))
raise SystemExit(1 if bad else 0)
PY
JOB_ID="$(python3 -c "import json,os; d=json.load(open(os.path.expanduser('~/cutover-after.json'))); print(next((v[1][0] for v in d.values() if v[1]), ''))")"
[ -n "$JOB_ID" ] || rollback "no job id to test"
CODE="$(curl -s -m 15 -o /dev/null -w '%{http_code}' "localhost:8000/api/jobs/$JOB_ID/public")"
[ "$CODE" = 200 ] && echo "job page opens (HTTP 200)" || rollback "a job page answered HTTP $CODE"

echo "--- 9. Turn the crawl scheduler back on"
env_edit scheduler-on || rollback "could not edit .env"
sudo systemctl restart aidjobs-backend || rollback "could not restart the backend"
wait_up || rollback "the backend did not come back after turning the scheduler on"
curl -s -m 10 localhost:8000/api/db/status | grep -q '"ok":true' && echo "db status ok" || rollback "/api/db/status is not ok"
echo
echo "RESULT: OK. The backend now reads the Lightsail database."
echo "Kept (all mode 600): old .env $BACKUP; final dump ~/aidjobs-pre-cutover-$TS.dump; new passwords $NEWENV; $HOME/.aws-db-copy-secrets."
echo "Delete the .env backup after the rollback window; copy the dump off the server; do not shred the secrets file until the plan says so. Log: $LOG"
