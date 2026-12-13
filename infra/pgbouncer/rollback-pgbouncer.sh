#!/bin/bash
# Puts the backend back on a direct database connection: restores the .env saved by
# cutover-pgbouncer.sh (the OLDEST env-backup-before-pgbouncer-*, i.e. the one from before the
# first cutover) and restarts the backend. PgBouncer stays installed and running, unused.
# Prints no secret.
set -uo pipefail

ENVFILE=/home/ubuntu/AidJobs/apps/backend/.env
BK="$(ls -1tr /home/ubuntu/env-backup-before-pgbouncer-* 2>/dev/null | head -1)"
[ -n "$BK" ] || { echo "ABORT: no env-backup-before-pgbouncer-* file found"; exit 1; }
echo "restoring $BK"
install -m 600 "$BK" "$ENVFILE" || { echo "ABORT: could not restore the .env"; exit 1; }
sudo systemctl restart aidjobs-backend || { echo "FAIL: the restart failed"; exit 1; }
for i in $(seq 1 15); do
  sleep 8
  c=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/api/db/status)
  echo "db/status attempt $i: $c"
  [ "$c" = 200 ] && { echo "backend: $(systemctl is-active aidjobs-backend); direct database connection restored"; exit 0; }
done
echo "FAIL: the backend did not come back; check journalctl -u aidjobs-backend"
exit 1
