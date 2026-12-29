# Crawler cutover (S-5)

The backend runs as two systemd units on the Lightsail host:

| Unit | Program | Role | Memory cap |
| --- | --- | --- | --- |
| `aidjobs-backend` | `uvicorn main:app --workers 1` | `web` | 800M |
| `aidjobs-crawler` | `crawl_worker.py` | `crawler` | 500M, plus 200M of swap |

Both units read the same `apps/backend/.env`. Each unit sets `AIDJOBS_PROCESS_ROLE` and `AIDJOBS_CRAWL_CONCURRENCY=1` with `/usr/bin/env` in `ExecStart`, which wins over `.env`. To change the crawl slots, change both units and `infra/lightsail/crawler-undo.conf` together in git.

The helper `apps/backend/scripts/lightsail_units.sh` does every unit action below. Never print `.env` or a process's whole environment.

## Pre-merge read-only checks

Run on the server as `ubuntu` before the cutover merge. None of these changes anything.

```bash
cd ~/AidJobs
systemctl --version | head -n 1          # 243 or newer (ExecCondition); production is 255
test -x /usr/bin/env && echo env-ok
free -m
systemctl show aidjobs-backend -p MemoryCurrent -p MemoryPeak
ls /etc/systemd/system/aidjobs-backend.service.d/
# No drop-in may replace ExecStart or set the role or crawl slots:
grep -l -E 'ExecStart|AIDJOBS_PROCESS_ROLE|AIDJOBS_CRAWL_CONCURRENCY|MemoryMax' \
  /etc/systemd/system/aidjobs-backend.service.d/* || echo no-conflicting-drop-in
systemctl list-unit-files 'aidjobs*'      # only aidjobs-backend before the cutover
systemctl is-active aidjobs-backend pgbouncer caddy
sudo grep -c query_wait_timeout /var/log/postgresql/pgbouncer.log   # baseline for the live check
NAMES="AIDJOBS_DB_URL AIDJOBS_DISABLE_SCHEDULER AIDJOBS_PROCESS_ROLE AIDJOBS_CRAWL_CONCURRENCY RESEND_API_KEY AIDJOBS_HEALTH_TO AIDJOBS_HEALTH_FROM"
if command -v node >/dev/null; then
  node scripts/env_check.mjs $NAMES
else
  # The host may have no Node; print only whether each name is set.
  apps/backend/.venv/bin/python -c 'import sys; from dotenv import dotenv_values; e = dotenv_values("apps/backend/.env"); [print(n, "set" if (e.get(n) or "").strip() else "not set") for n in sys.argv[1:]]' $NAMES
fi
```

`RESEND_API_KEY` and `AIDJOBS_HEALTH_TO` must be set, or the crawler alarm is only logged.

Database and scheduler switch, read only:

```bash
cd ~/AidJobs/apps/backend
.venv/bin/python - <<'EOF'
import psycopg2
from dotenv import dotenv_values
env = dotenv_values(".env")
print("scheduler disabled:", (env.get("AIDJOBS_DISABLE_SCHEDULER") or "").lower() == "true")
role = (env.get("AIDJOBS_PROCESS_ROLE") or "").strip().lower() or "unset"
print("AIDJOBS_PROCESS_ROLE in .env:", role if role in ("unset", "all", "web", "crawler") else "other")
conn = psycopg2.connect(env["AIDJOBS_DB_URL"], connect_timeout=5)
conn.set_session(readonly=True)
cur = conn.cursor()
cur.execute("SELECT holder_role, expires_at > now() FROM scheduler_lease WHERE name = 'crawl_scheduler'")
print("lease:", cur.fetchall())
cur.execute("SELECT count(*) FROM crawl_requests WHERE status IN ('queued', 'running')")
print("open crawl requests:", cur.fetchone()[0])
cur.execute("SELECT count(*) FROM catalogue_signals WHERE consumed_at IS NULL")
print("pending signals:", cur.fetchone()[0])
cur.execute("SELECT count(*) FROM crawl_logs WHERE status = 'running'")
print("running crawls:", cur.fetchone()[0])
conn.close()
EOF
```

Expected: scheduler disabled `False`; `AIDJOBS_PROCESS_ROLE` in `.env` `unset` or `all` (the units override it, but a git revert would use it again); lease `[('all', True)]`; 0 open requests and 0 pending signals; ideally 0 running crawls (a running crawl is interrupted by the restart). `MemoryPeak` of the combined process should be well under 800M.

## Cutover

Needs its own owner approval naming the head commit, at a quiet time (not near midnight UTC, not Sunday 09:45–10:30 IST).

Merging runs Deploy Lightsail. `lightsail_deploy.sh` then:

1. pulls `main`, rebuilds the venv and applies and checks migrations;
2. stops `aidjobs-crawler` if it is installed (it is not on the first cutover);
3. installs both units (`lightsail_https_sync.sh --install-only` starts only the website);
4. restarts `aidjobs-backend` as role `web`; the old role `all` process releases the lease as it stops;
5. waits for `/api/healthz` and checks that the running website is role `web`;
6. enables and starts `aidjobs-crawler`, checks its role and slots, and waits up to 90 s for the crawler to hold the lease.

If any of steps 2 to 6 fails, the deploy fails and says crawling is off or unconfirmed. A crawler with the wrong role or slots is stopped and disabled. A crawler that did not start or stopped during step 6 stays enabled and may restart by itself. After a lease timeout the crawler stays enabled and running and may take the lease later. Read `journalctl -u aidjobs-backend -n 100` and `journalctl -u aidjobs-crawler -n 100`, then fix and rerun Deploy Lightsail, or undo.

### Syncing Caddy and the units by hand

`bash apps/backend/scripts/lightsail_https_sync.sh` on its own refreshes Caddy and then runs the same sequence: crawler off, both units installed, website restarted and checked, crawler started. Only the deploy and bootstrap scripts pass `--install-only`, because they restart the website and start the crawler themselves.

## Live checks after merge

1. `/api/healthz` `git_sha` equals the squash SHA, and `/api/db/status` answers ok.
2. Both units active: `systemctl is-active aidjobs-backend aidjobs-crawler`.
3. The lease is held by the crawler:
   `cd ~/AidJobs/apps/backend && .venv/bin/python -m app.crawler_watch lease` prints `crawler`.
   `/api/admin/crawl/status` (admin session) shows under `data`: `scheduler.role` `crawler`, `pool.global_max` 1 and `crawler_alarm.active` false.
4. A crawl is followed by a website pass and a revalidate 200. Wait for a scheduled crawl that changes jobs:
   - `journalctl -u aidjobs-crawler` shows the crawl;
   - `journalctl -u aidjobs-backend` then shows `catalogue signal(s) consumed`, `[catalogue_rebuild] pass done` and `[catalogue_revalidate] frontend answered 200`.
   Allow at least 5 minutes for the pass: passes start at least 5 minutes apart (`pass armed in …s` shows the wait). If the log shows `revalidate hook skipped`, the website already had that catalogue; wait for a later crawl that changes jobs.
5. Memory per unit: `systemctl show aidjobs-backend aidjobs-crawler -p Id -p MemoryCurrent -p MemoryPeak -p MemorySwapCurrent`.
6. Database connections: no `[db_pool] wait timeout` lines in either unit and no PgBouncer `query_wait_timeout` lines.
   ```bash
   journalctl -u aidjobs-backend -u aidjobs-crawler --since '-1h' | grep -c '\[db_pool\] wait timeout'
   sudo grep -c query_wait_timeout /var/log/postgresql/pgbouncer.log
   ```
   Compare the PgBouncer count with a reading taken before the cutover, or look at the timestamps of any matches.
7. Next day, the daily pass: `journalctl -u aidjobs-crawler -o short --since yesterday | grep 'Daily pass for <date>'`.
   - One continuous series from a single crawler PID, starting about a minute after 00:00 UTC. The line repeats each batch while rows or shelf probes remain, and the series ends with `0 left for the next round`. Shelf probes can add more lines with `0 left`, so check that the series has stopped for the rest of the day.
   - None in `journalctl -u aidjobs-backend` since the cutover.
   - A crawler restart that day starts a new series under a new PID. Check restarts with `systemctl show aidjobs-crawler -p ActiveEnterTimestamp -p MainPID` and `journalctl -u aidjobs-crawler --since yesterday | grep 'crawl program started'`. `NRestarts` misses deploy and manual restarts.
8. No `[crawler_watch] ALARM` or `could not read the scheduler lease` lines in the website log.

## Alarm

The website (role `web`) reads the scheduler lease every minute. If the crawler has not held a live lease for 10 minutes, it logs `[crawler_watch] ALARM` and mails `AIDJOBS_HEALTH_TO` through the crawl-health mail settings. The same alarm is raised when the lease holder changes 3 times within an hour, as with a crash-looping crawler. It repeats the mail every 6 hours and mails once when the crawler is steady again. If the lease cannot be read 10 times in a row, the website logs an ERROR. `/api/db/status` is unchanged.

`aidjobs-crawler` restarts itself after a crash or a watchdog timeout (120 s without a heartbeat). It stays down after exit 2 (refused settings) or exit 3 (scheduler did not start: `AIDJOBS_DISABLE_SCHEDULER=true` or no `catalogue_signals` table). Fix the cause, then `sudo systemctl restart aidjobs-crawler`.

## Undo

### Immediate undo (on the server, no git change)

```bash
cd ~/AidJobs
bash apps/backend/scripts/lightsail_units.sh undo
```

This disables and stops `aidjobs-crawler`, installs `infra/lightsail/crawler-undo.conf` as `/etc/systemd/system/aidjobs-backend.service.d/zz-crawler-undo.conf`, restarts `aidjobs-backend` as role `all`, checks its health and waits up to 3 minutes for role `all` to hold the lease. The drop-in also lifts the website's memory cap, as before S-5.

By hand, if the helper cannot run:

```bash
sudo systemctl disable --now aidjobs-crawler
sudo cp ~/AidJobs/infra/lightsail/crawler-undo.conf \
  /etc/systemd/system/aidjobs-backend.service.d/zz-crawler-undo.conf
sudo systemctl daemon-reload
sudo systemctl restart aidjobs-backend
# The website needs time to start; retry for up to 2 minutes.
deadline=$((SECONDS + 120))
while ! curl -fsS -m 5 http://127.0.0.1:8000/api/healthz 2>/dev/null; do
  if [ "$SECONDS" -ge "$deadline" ]; then
    echo 'aidjobs-backend did not answer within 2 minutes' >&2
    break
  fi
  sleep 2
done
```

While that drop-in exists, the crawler unit will not start, and every later deploy keeps the undo and prints `UNDO STATE`.

Once role `all` holds the lease it clears the split's leftovers by itself (`[crawler_watch] role all cleared leftovers`):

- unconsumed catalogue signals are marked consumed and then applied as the website would have: expired jobs leave the index, a catalogue pass is requested and search-engine notices are sent. Old consumed signals are deleted;
- running crawl requests whose run ended are settled from that run; other queued or running requests are cancelled, so start them again if still wanted.

To split again: `bash apps/backend/scripts/lightsail_units.sh resume`.

### Permanent undo (git revert)

1. Do the immediate undo first. The old deploy script does not know `aidjobs-crawler`. If a revert is deployed without this step, the running crawler stops by itself within about a minute of `infra/lightsail/aidjobs-crawler.service` disappearing and releases the lease, but catalogue signals it left behind are not applied.
2. Open a PR with `git revert <S-5 squash SHA>` and merge it with its own approval.
3. After that deploy, confirm `[aidjobs] process role: all` in the website log and `scheduler.role` `all` on `/api/admin/crawl/status`. Then check that `.env` will still give role `all` once the drop-in is gone:
   ```bash
   cd ~/AidJobs/apps/backend
   .venv/bin/python -c 'from dotenv import dotenv_values; r = (dotenv_values(".env").get("AIDJOBS_PROCESS_ROLE") or "").strip().lower() or "unset"; print("AIDJOBS_PROCESS_ROLE in .env:", r if r in ("unset", "all", "web", "crawler") else "other")'
   ```
   Continue only on `unset` or `all`.
4. With the owner's approval for host deletes, remove the leftovers:
   ```bash
   sudo systemctl disable --now aidjobs-crawler
   sudo rm /etc/systemd/system/aidjobs-backend.service.d/zz-crawler-undo.conf
   sudo rm /etc/systemd/system/aidjobs-crawler.service
   sudo rm -r /etc/systemd/system/aidjobs-crawler.service.d
   sudo systemctl daemon-reload
   sudo systemctl restart aidjobs-backend
   ```

The code before S-5 does not clear leftover signals or requests, so let step 1 finish and see the lease held by role `all` before reverting.
