#!/usr/bin/env bash
# AidJobs: switch the backend from Supabase to the Lightsail database (plan step 5).
# Plan: docs/architecture/supabase-to-aws-migration-plan.md. Runs ON THE LIGHTSAIL SERVER.
#
#   bash ~/aws-cutover.sh <database endpoint>
#
# Needs: ~/aws-db-copy.sh and ~/.aws-db-copy-secrets (see that script), the backend running.
# What it does, in order:
#   0. records what the live site answers now (totals and the first 20 ids of fixed searches);
#   1. copies the current .env to a mode-600 backup;
#   2. stops the backend (the crawler stops with it);
#   3. runs aws-db-copy.sh for the real database `aidjobs` (final dump of Supabase, restore,
#      grants, row-count comparison; it must end with RESULT: OK, i.e. no differing table);
#   4. clears crawl locks (they belong to the process just stopped);
#   5. replaces the SUPABASE_DB_URL line of .env with the new URL (and adds PGSSLMODE=require);
#      the file is never read to the screen, only counted;
#   6. starts the backend and waits for it;
#   7. checks that /api/healthz and /api/db/status are ok and that the fixed searches answer
#      exactly as before (the crawler has been off since step 2, so they must be identical).
# Any failure after step 1 puts the old .env back and restarts the backend on Supabase.
set -uo pipefail
umask 077

ENDPOINT="${1:?usage: aws-cutover.sh <database endpoint>}"
APPDIR=/home/ubuntu/AidJobs/apps/backend
ENVF="$APPDIR/.env"
NEWENV="$HOME/.aidjobs-aws-aidjobs.env"
TS="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP="$HOME/env-backup-before-aws-$TS"
LOG="$HOME/aws-cutover-$TS.log"
exec > >(tee -a "$LOG") 2>&1
echo "=== aws-cutover $TS ==="

ENV_CHANGED=0
rollback() {
  echo
  echo "!!! ROLLBACK: $1"
  if [ "$ENV_CHANGED" = 1 ] && [ -f "$BACKUP" ]; then cp "$BACKUP" "$ENVF" && echo "old .env restored"; fi
  sudo systemctl start aidjobs-backend
  for i in $(seq 1 60); do sleep 3; curl -s -m 3 localhost:8000/api/healthz >/dev/null 2>&1 && { echo "backend is back on its previous database after $((i*3))s"; break; }; done
  echo "RESULT: ROLLED BACK (log $LOG)"
  exit 1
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

echo "--- 0. Before: the live answers, and the preconditions"
[ -f "$HOME/aws-db-copy.sh" ] && [ -f "$HOME/.aws-db-copy-secrets" ] && [ -f "$ENVF" ] || { echo "FAIL: a needed file is missing"; exit 2; }
systemctl is-active --quiet aidjobs-backend || { echo "FAIL: the backend is not running"; exit 2; }
curl -s -m 5 localhost:8000/api/healthz | grep -q '"status":"ok"' || { echo "FAIL: /api/healthz is not ok"; exit 2; }
snapshot "$HOME/cutover-before.json" || { echo "FAIL: could not record the searches"; exit 2; }

echo "--- 1. Backup of .env"
cp "$ENVF" "$BACKUP"; chmod 600 "$BACKUP"; echo "saved $BACKUP (not printed)"

echo "--- 2. Stop the backend"
sudo systemctl stop aidjobs-backend || rollback "could not stop the backend"
sleep 2

echo "--- 3. Final copy into the real database"
RESET_FINAL=yes bash "$HOME/aws-db-copy.sh" "$ENDPOINT" aidjobs --personal-tables
COPY_RC=$?
sleep 2
[ "$COPY_RC" = 0 ] && tail -3 "$HOME/aws-db-copy-aidjobs.log" | grep -q "RESULT: OK" || rollback "the copy did not end with RESULT: OK (exit $COPY_RC)"

echo "--- 4. Clear crawl locks left by the stopped process"
. "$HOME/.aws-db-copy-secrets"
PGPASSWORD="$MASTER_PW" /usr/lib/postgresql/17/bin/psql -X -tA -v ON_ERROR_STOP=1 \
  "host=$ENDPOINT port=5432 user=dbmasteruser dbname=aidjobs sslmode=require" \
  -c "delete from public.crawl_locks" || rollback "could not clear crawl locks"
unset MASTER_PW SRC_PW

echo "--- 5. Point the backend at the new database"
ENV_CHANGED=1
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
# The crawl scheduler stays off until the checks pass (step 8), so nothing writes to the new
# database between the final copy and the comparison.
out.append("AIDJOBS_DISABLE_SCHEDULER=true")
tmp = envf + ".new"
open(tmp, "w", encoding="utf-8").write("\n".join(out) + "\n")
os.chmod(tmp, mode)
os.replace(tmp, envf)
print("SUPABASE_DB_URL lines replaced: %d (added if none); PGSSLMODE=require set" % replaced)
PY

echo "--- 6. Start the backend"
sudo systemctl start aidjobs-backend || rollback "could not start the backend"
UP=0
for i in $(seq 1 60); do
  sleep 3
  if curl -s -m 3 localhost:8000/api/healthz | grep -q '"status":"ok"'; then UP=1; echo "up after $((i*3))s"; break; fi
done
[ "$UP" = 1 ] || rollback "the backend did not come up within 3 minutes"

echo "--- 7. Checks"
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

echo "--- 8. Turn the crawl scheduler back on"
python3 - "$ENVF" <<'PY' || rollback "could not edit .env"
import os, sys
envf = sys.argv[1]
mode = os.stat(envf).st_mode & 0o777
lines = open(envf, encoding="utf-8").read().splitlines()
keep = [l for l in lines if l != "AIDJOBS_DISABLE_SCHEDULER=true"]
tmp = envf + ".new"
open(tmp, "w", encoding="utf-8").write("\n".join(keep) + "\n")
os.chmod(tmp, mode)
os.replace(tmp, envf)
print("scheduler switch removed (%d line)" % (len(lines) - len(keep)))
PY
sudo systemctl restart aidjobs-backend || rollback "could not restart the backend"
UP=0
for i in $(seq 1 60); do
  sleep 3
  if curl -s -m 3 localhost:8000/api/healthz | grep -q '"status":"ok"'; then UP=1; echo "up after $((i*3))s"; break; fi
done
[ "$UP" = 1 ] || rollback "the backend did not come back after turning the scheduler on"
curl -s -m 10 localhost:8000/api/db/status | grep -q '"ok":true' && echo "db status ok" || rollback "/api/db/status is not ok"
echo
echo "RESULT: OK. The backend now reads the Lightsail database. Old .env kept at $BACKUP (delete after the rollback window). Log: $LOG"
