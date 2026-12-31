# Per-job confirmation rule

The daily check of jobs that no listing crawl has seen for 7 days (contract section 6, amendment of 31 December 2026; plan in `docs/architecture/per-job-check-trial-2026-12-30.md` section 8).

The run starts with the daily task at about 00:01 UTC, after deadline expiry. It checks one job at a time for at most 45 minutes and records the day in `job_check_days`. Days are UTC calendar days.

| Age of the job | Open | Closed | Can't tell |
| --- | --- | --- | --- |
| 7 to 13 days | kept | expired | kept, checked again tomorrow |
| 14 days or more, visible | kept | expired | hidden |
| hidden, under 30 days | restored | expired | stays hidden |
| hidden, 30 days or more | restored | expired | expired |

Age is the run's UTC day minus the UTC date of the later of `last_seen_at` and `last_confirmed_at`. A job hidden by D-7 and not checked since is due on the first run. Hidden jobs are checked weekly after that, and on the first run after hiding that falls on or after day 30. A job hidden when already past 30 days is therefore checked again the next day.

A job waits for the next day, unchanged, when its source has a crawl running or holds a crawl lock at the time of writing, when its address cannot be planned, or when a shared host budget stays used up. A check held up by such a budget (Workday allows 4 requests in 2 minutes) moves behind the other checks and is tried again after 30 seconds, up to three times in a row and 15 minutes of waiting a day.

## Modes

The mode is the constant `MODE` in `apps/backend/contracts/job_check_mode.py`. Only an approved pull request changes it.

| Mode | What runs |
| --- | --- |
| `off` | D-7 only. |
| `report` | D-7, then the new run. The run writes only `job_check_days`, plus the temporary `crawl_locks` row that plan section 8.4 requires while a Sites engine host is checked. Without the migration it acts as `off`. |
| `live` | The new rule replaces D-7's unread-source hiding and 60-day re-check. |
| `hold` | No checks and no D-7. Deadline expiry and restoring a job on its next sighting continue. No row is written. |

In `live` and `hold`, a missing migration or a failed lookup stops the daily pass with an error that is retried. D-7 does not come back.

## The override

`AIDJOBS_JOB_CHECK_HOLD=1` turns `live` into `hold` and `report` into `off`. It cannot switch the rule on. Empty, `0`, `false`, `no` and `off` leave the override off; any other value turns it on.

Both units, `aidjobs-backend` and `aidjobs-crawler`, read `/home/ubuntu/AidJobs/apps/backend/.env`, so one line there reaches both once they restart. Use it only with the owner's approval. Never print `.env` or a process's whole environment.

### Turn it on

On the server as `ubuntu`:

```bash
cd ~/AidJobs
# Stop the crawler first, so a run in progress writes nothing more.
bash apps/backend/scripts/lightsail_units.sh stop-crawler
sed -i '/^[[:space:]]*\(export[[:space:]]\+\)\?AIDJOBS_JOB_CHECK_HOLD=/d' apps/backend/.env
# Start on a fresh line even if the file has no final newline.
[ -n "$(tail -c 1 apps/backend/.env)" ] && echo >> apps/backend/.env
echo 'AIDJOBS_JOB_CHECK_HOLD=1' >> apps/backend/.env
bash apps/backend/scripts/lightsail_units.sh apply
```

`apply` restarts the website, waits for its health check, starts the crawler and waits until it holds the scheduler lease. The website is briefly unavailable. If `apply` fails, follow `docs/runbooks/crawler-cutover.md`.

Confirm that each running process has the setting. This prints only a count per unit (expected `1`):

```bash
for u in aidjobs-backend aidjobs-crawler; do
  pid=$(systemctl show -p MainPID --value $u)
  [ "$pid" != 0 ] && echo "$u $(tr '\0' '\n' < /proc/$pid/environ | grep -c '^AIDJOBS_JOB_CHECK_HOLD=1$')"
done
```

If the crawler cutover has been undone (`lightsail_units.sh mode` prints `undo`), only `aidjobs-backend` runs and the same steps apply.

A run stopped this way leaves its row in state `running`. Nothing it had checked is written unless the override is removed on the same UTC day.

### Turn it off

```bash
cd ~/AidJobs
sed -i '/^[[:space:]]*\(export[[:space:]]\+\)\?AIDJOBS_JOB_CHECK_HOLD=/d' apps/backend/.env
bash apps/backend/scripts/lightsail_units.sh apply
```

The check above then prints `0` for each unit. After a hold, the next live run continues from the stored dates. If the hold lasted several days, look at the preview below first, because the backlog may trip the brake.

## Alerts

Each day's alerts are in `job_check_days.counts -> 'alerts'`. In `report` mode they describe what would have happened. A removal is an expiry or a hide. On a `braked` day no removal is written, confirmations and restorations still are, and the next day checks those jobs again.

| Alert | State | Meaning | What to do |
| --- | --- | --- | --- |
| `brake_day` | braked | More removals were proposed (`removals_proposed`) than the daily limit (`brake_day`: 40 or 1.5% of open jobs), or than an allowance allows. | Find the sources with `proposed_removals`. If the removals are right, release the brake. |
| `brake_week` | braked | Removals over seven days including today (`week_removals`) would pass the limit (`brake_week`: 80 or 3%). | As for `brake_day`. |
| `outage` | skipped | Our crawler looks unhealthy. `outage_reasons` names the condition and `gate` holds the numbers. | Check crawling. The gate reopens by itself. |
| `network` | braked | More than half of the fetched checks failed to connect, across three or more hiring systems. | Check the server's network. |
| `controls` | braked | Fewer than two of three recently seen control jobs came back open. `counts -> 'controls'` lists them. | Look at those jobs. Repeated failures point to a classifier or network fault. With `time_limit` beside it, there was too little time left to fetch them. |
| `guarded` | any | Some can't-tell jobs were not hidden or expired because their source has no listing crawl attempt more than 10 minutes after the job's last sighting and within 4 days (10 for paused sources). | See `guarded_sources`. The weekly retry also reactivates sources paused by hand, so their jobs are guarded only until that retry has run. |
| `late` | skipped | The run first started after that day's mail or its deadline, usually after a deploy. | None. The next day runs normally. |
| `time_limit` | any | Fetching stopped at 45 minutes, five minutes before the mail deadline, or because one check hung for four minutes. Unchecked jobs wait. Control fetches stop starting two minutes before the mail deadline or after five minutes. | Act only if it repeats. |
| `cap` | any | The daily cap (200 or 5% of open jobs) or the per-source cap (50 or a quarter of the cap) was reached. Unchecked jobs wait. | Act only if it repeats. |
| `error` | skipped, or applied with `internal_errors` | The run failed. A live run is retried up to five times inside its 45 minutes; a report run is not retried. If a live run cannot even start, it retries until the mail deadline and leaves no row. On a finished day, `counts ->> 'internal_errors'` is not zero: the classifier returned its own failure for that many checks, and those jobs wait for the next day. | Read the log: `journalctl -u aidjobs-crawler --since today \| grep -E 'job_check\|Per-job check'`. |

Outage reasons:

- `read_share`: under 75% of sources with jobs were read in 96 hours. Counts active sources and those auto-paused in the last 14 days.
- `crawl_volume`: listing crawls in 24 hours number under 15% of active sources.
- `failure_rate`: half or more of those crawls failed.
- `overdue`: over 20% of active sources are more than 6 hours overdue.

## Running the queries

Every query in this runbook except `undo` only reads. Open the SSH tunnel to the database (local port 15432, as `scripts/backup-aws-db.ps1` does), save one block to a file and run it from PowerShell at the repository's root with the read-only login:

```powershell
& .\scripts\with-readonly-db.ps1 -Libpq -- psql -X -v ON_ERROR_STOP=1 -f query.sql
```

`apps/backend/tests/test_job_check_run_db.py` runs every block, so keep the `-- name:` line and do not add unnamed sql blocks.

## Looking at recent days

```sql
-- name: days
SELECT day, mode, state,
       counts ->> 'skip_reason' AS skip_reason,
       counts -> 'alerts' AS alerts,
       counts -> 'outage_reasons' AS outage_reasons,
       round(extract(epoch FROM finished_at - started_at) / 60, 1) AS minutes,
       (counts ->> 'due')::int AS due,
       (counts ->> 'checked')::int AS checked,
       (counts ->> 'kept')::int AS kept,
       (counts ->> 'removed')::int AS removed,
       (counts ->> 'hidden')::int AS hidden,
       (counts ->> 'restored')::int AS restored,
       (counts ->> 'cant_tell')::int AS cant_tell,
       (counts ->> 'cant_tell_no_fetch')::int AS cant_tell_no_fetch,
       (counts ->> 'waiting')::int AS waiting,
       (counts ->> 'guarded')::int AS guarded,
       (counts ->> 'still_hidden')::int AS still_hidden,
       (counts ->> 'removals_proposed')::int AS proposed,
       (counts ->> 'removals_discarded')::int AS discarded,
       (counts ->> 'allowance_removals')::int AS under_allowance,
       (counts ->> 'brake_day')::int AS brake_day,
       (counts ->> 'week_removals')::int AS week_removals,
       (counts ->> 'brake_week')::int AS brake_week
  FROM job_check_days
 ORDER BY day DESC
 LIMIT 14;
```

Which sources a braked day would have removed jobs from. Withheld removals are not stored one by one, so this estimates them from the day's verdicts and the jobs' current state.

```sql
-- name: proposed_removals
WITH d AS (
  SELECT day, pending FROM job_check_days WHERE state = 'braked' ORDER BY day DESC LIMIT 1
),
v AS (
  SELECT d.day, e ->> 'source_id' AS source_id, e ->> 'system' AS system,
         e ->> 'verdict' AS verdict, (e ->> 'was_hidden')::boolean AS was_hidden,
         d.day - (greatest((e ->> 'seen')::timestamptz, j.last_confirmed_at)
                  AT TIME ZONE 'UTC')::date AS age
    FROM d, jsonb_array_elements(d.pending) e
    JOIN jobs j ON j.id = (e ->> 'id')::uuid
)
SELECT v.day, v.source_id, s.org_name, s.status, v.system,
       count(*) FILTER (WHERE verdict = 'closed') AS closed,
       count(*) FILTER (WHERE verdict = 'unknown' AND NOT was_hidden AND age >= 14) AS to_hide,
       count(*) FILTER (WHERE verdict = 'unknown' AND was_hidden AND age >= 30) AS to_expire
  FROM v LEFT JOIN sources s ON s.id = v.source_id::uuid
 WHERE verdict = 'closed'
    OR (verdict = 'unknown' AND age >= CASE WHEN was_hidden THEN 30 ELSE 14 END)
 GROUP BY 1, 2, 3, 4, 5
 ORDER BY count(*) DESC, 3;
```

```sql
-- name: guarded_sources
SELECT d.day, p.key AS source_id, s.org_name, s.status, s.last_crawled_at,
       (p.value ->> 'guarded')::int AS guarded
  FROM job_check_days d
 CROSS JOIN jsonb_each(d.per_source) p
  LEFT JOIN sources s ON s.id = p.key::uuid
 WHERE d.day = (SELECT max(day) FROM job_check_days WHERE state IN ('applied', 'braked'))
   AND (p.value ->> 'guarded')::int > 0
 ORDER BY guarded DESC, 3;
```

### Preview before a run

`contracts.job_check_select.preview(cursor, now)` returns how many jobs would be due, the limits and the outage gate. It only reads and works before the migration is applied. `select_due(cursor, now, has_column=False)` and `outage_gate(cursor, now)` give the two parts. Run it from `apps/backend` on a read-only connection, for example through `scripts/with-readonly-db.ps1`:

```python
import os
from datetime import datetime, timezone
import psycopg2
from contracts.job_check_select import preview

conn = psycopg2.connect(os.environ["AIDJOBS_READONLY_DB_URL"], connect_timeout=10)
conn.set_session(readonly=True)
print(preview(conn.cursor(), datetime.now(timezone.utc)))
conn.close()
```

## Releasing the brake

The brake is released only by an allowance: a dated entry in `ALLOWANCES` in `apps/backend/contracts/job_check_rules.py`, set by an approved pull request. There is no environment setting for it.

1. Find the cause with `days` and `proposed_removals`. If a classifier rule is wrong, fix that instead.
2. Add an entry. Both dates are UTC days and included. `maximum` is removals per day. `sources` is an optional tuple of source ids.

   ```python
   ALLOWANCES: tuple[Allowance, ...] = (
       Allowance(date(2027, 1, 13), date(2027, 1, 15), 60),
       # or for named sources only:
       # Allowance(date(2027, 1, 15), date(2027, 1, 16), 60, sources=("<source id>",)),
   )
   ```

   For switch-on, the plan sets three days at the projected estimate plus 10%. **The allowance must cover the busiest day** in its range. Use the `allowance` column of the `following` query, which takes the busiest of switch-on day and the three days after it. The `projection` query shows only first days, so sizing from it alone can miss later expiries, such as the iCIMS jobs that pass 30 days on 15–16 January 2027.

   The switch-on pull request must also update the tests that pin `MODE` and `ALLOWANCES`, and the mail's brake wording, so that a day braked under an allowance reports the allowance's limit.
3. Merge before the first day's run (00:01 UTC). A day already recorded as `braked` is not run again.
4. After the run, `under_allowance` in `days` shows the removals made under it.

Rules enforced in code:

- An allowance covers 1 to 7 days. A longer one fails when the module loads, and the unit tests catch it.
- The daily limit is the smaller of `maximum` and 25% of open jobs. The 25% ceiling applies to all of the day's removals, including those outside the named sources.
- Removals covered by the allowance answer only to that limit. Going over it brakes the whole day with `brake_day`.
- Removals outside the named sources keep the ordinary brakes.
- **Removals made under an allowance are excluded from later seven-day totals.**
- An allowance never overrides the outage gate, `network`, `controls` or the per-job guard.
- If the allowance would brake a day that the ordinary brakes allow, the ordinary brakes apply and those removals count as ordinary.
- When entries overlap, the first one listed applies. Put the switch-on days and any extra days for one source into one entry, or into entries that do not overlap. A three-day allowance from 13 January ends on 15 January, so covering 16 January takes a fourth day.

An expired entry does nothing and can be removed in a later pull request. The test `test_the_constant_is_report_and_no_allowance_is_set` changes with the first entry.

## Judging the report-only week

The week starts with the first report day that ran. The `late` day of the deploy does not count. All five criteria must pass.

| Criterion | Query |
| --- | --- |
| At least six complete days of seven | `complete_days` |
| No known-open job called closed, in at least 80 | `known_open` |
| At least 90% of at least 60 known-closed jobs on validated systems called closed | `known_closed` |
| No refusal caused by checks on a host without a fixed limit | `refusals` |
| The owner has reviewed per-source totals for switch-on day | `switch_on`, `projection` |

**On failure.** If one system's rule is at fault, that system drops to unvalidated by pull request and the week can still pass. Put its name in the `dropped` list of `known_open` and `known_closed` to judge the rest. Otherwise fix the cause and run three more report-only days.

**Extended days get no validation fetches.** Validation runs only on the first seven report days that ran, so the three extra days add to `complete_days`, `refusals` and the projections but not to `known_open` or `known_closed`. If those samples are too small or need repeating, the fix pull request must extend `VALIDATION_DAYS` in `apps/backend/contracts/job_check_report.py` and say which samples count.

### Complete days

A complete day finished its run: `applied` or `braked`. A braked day still checked and judged every job, and is expected while no allowance is set. Skipped, unfinished and missing days are incomplete. `last_three` judges three extra days after a fix.

```sql
-- name: complete_days
WITH r AS (
  SELECT day, state, counts FROM job_check_days WHERE mode = 'report'
),
w AS (
  SELECT min(day) FILTER (WHERE state IN ('applied', 'braked')) AS first_day,
         max(day) AS last_day
    FROM r
),
c AS (
  SELECT w.first_day, w.last_day,
         count(*) FILTER (WHERE r.day < w.first_day + 7
                            AND r.state IN ('applied', 'braked')) AS complete_days,
         count(*) FILTER (WHERE r.day < w.first_day + 7 AND r.state = 'braked') AS braked_days,
         count(*) FILTER (WHERE r.day < w.first_day + 7 AND r.state IN ('applied', 'braked')
                            AND r.counts -> 'alerts' ? 'time_limit') AS time_limited_days,
         count(*) FILTER (WHERE r.day > w.last_day - 3
                            AND r.state IN ('applied', 'braked')) AS last_three
    FROM w LEFT JOIN r ON true
   GROUP BY w.first_day, w.last_day
)
SELECT first_day, first_day + 6 AS seventh_day, complete_days, braked_days,
       time_limited_days, complete_days >= 6 AS pass, last_day, last_three
  FROM c;
```

### Known-open and known-closed jobs

Each job counts once. Every recorded sample counts as tested, including refusals and network failures. A known-open job fails if any check called it closed. A known-closed job is judged by its latest check.

```sql
-- name: known_open
WITH dropped AS (SELECT ARRAY[]::text[] AS systems),
v AS (
  SELECT e ->> 'id' AS id, bool_or(e ->> 'verdict' = 'closed') AS closed
    FROM job_check_days d, dropped,
         jsonb_array_elements(coalesce(d.simulation -> 'validation', '[]')) e
   WHERE d.mode = 'report' AND e ->> 'expected' = 'open'
     AND (e ->> 'system') <> ALL (dropped.systems)
   GROUP BY 1
)
SELECT count(*) AS tested,
       count(*) FILTER (WHERE closed) AS called_closed,
       count(*) >= 80 AND count(*) FILTER (WHERE closed) = 0 AS pass
  FROM v;
```

```sql
-- name: known_closed
WITH dropped AS (SELECT ARRAY[]::text[] AS systems),
v AS (
  SELECT DISTINCT ON (e ->> 'id') e ->> 'id' AS id, e ->> 'verdict' AS verdict
    FROM job_check_days d, dropped,
         jsonb_array_elements(coalesce(d.simulation -> 'validation', '[]')) e
   WHERE d.mode = 'report' AND e ->> 'expected' = 'closed'
     AND (e ->> 'validated')::boolean
     AND (e ->> 'system') <> ALL (dropped.systems)
   ORDER BY e ->> 'id', d.day DESC
)
SELECT count(*) AS tested,
       count(*) FILTER (WHERE verdict = 'closed') AS called_closed,
       round(100.0 * count(*) FILTER (WHERE verdict = 'closed') / nullif(count(*), 0), 1)
         AS percent,
       count(*) >= 60
         AND count(*) FILTER (WHERE verdict = 'closed') * 10 >= count(*) * 9 AS pass
  FROM v;
```

To drop a system, write for example `ARRAY['lever']::text[]`.

These two show where wrong answers come from:

```sql
-- name: per_system
SELECT e ->> 'system' AS system, (e ->> 'validated')::boolean AS validated,
       e ->> 'expected' AS expected, count(*) AS samples,
       count(*) FILTER (WHERE e ->> 'verdict' = 'open') AS open,
       count(*) FILTER (WHERE e ->> 'verdict' = 'closed') AS closed,
       count(*) FILTER (WHERE e ->> 'verdict' = 'unknown') AS cant_tell
  FROM job_check_days d,
       jsonb_array_elements(coalesce(d.simulation -> 'validation', '[]')) e
 WHERE d.mode = 'report'
 GROUP BY 1, 2, 3
 ORDER BY 1, 3;
```

```sql
-- name: wrong_answers
SELECT d.day, e ->> 'system' AS system, e ->> 'expected' AS expected,
       e ->> 'verdict' AS verdict, e ->> 'outcome' AS outcome, e ->> 'reason' AS reason,
       s.org_name, e ->> 'id' AS job_id, j.apply_url
  FROM job_check_days d
 CROSS JOIN jsonb_array_elements(coalesce(d.simulation -> 'validation', '[]')) e
  LEFT JOIN sources s ON s.id = (e ->> 'source_id')::uuid
  LEFT JOIN jobs j ON j.id = (e ->> 'id')::uuid
 WHERE d.mode = 'report'
   AND ((e ->> 'expected' = 'open' AND e ->> 'verdict' = 'closed')
     OR (e ->> 'expected' = 'closed' AND e ->> 'verdict' <> 'closed'))
 ORDER BY 3 DESC, 2, 1;
```

Two classifier answers to keep in mind:

- A 404 from Oracle's detail API is can't tell (reason `oracle_gone`) until Oracle is validated.
- `http_gone` on Cornerstone deserves a look during the report week, because Cornerstone normally reports a closed job through its status (`csod_closed`).

```sql
-- name: watch_reasons
SELECT d.day, e ->> 'system' AS system, e ->> 'reason' AS reason, e ->> 'verdict' AS verdict,
       s.org_name, e ->> 'id' AS job_id, e ->> 'url' AS url
  FROM job_check_days d
 CROSS JOIN jsonb_array_elements(d.pending) e
  LEFT JOIN sources s ON s.id = (e ->> 'source_id')::uuid
 WHERE (e ->> 'system' = 'cornerstone' AND e ->> 'reason' = 'http_gone')
    OR e ->> 'reason' = 'oracle_gone'
 ORDER BY 1 DESC, 2, 5;
```

### Refusals

Counts refusals on due checks, control fetches and validation fetches. A refused listing crawl is not caused by checks and is left out.

```sql
-- name: refusals
WITH h AS (
  SELECT x.key AS host, x.value ->> 'system' AS system
    FROM job_check_days d, jsonb_each(d.hosts) x
   WHERE d.mode = 'report'
     AND NOT coalesce((x.value ->> 'fixed')::boolean, false)
     AND coalesce((x.value ->> 'refused')::int, 0)
       + coalesce((x.value ->> 'extra_refused')::int, 0) > 0
)
SELECT count(DISTINCT host) AS refusing_hosts,
       string_agg(DISTINCT host || ' (' || coalesce(system, '?') || ')', ', ') AS hosts,
       count(*) = 0 AS pass
  FROM h;
```

### Switch-on totals for the owner

The latest projection. It starts from the jobs as stored and uses each job's latest verdict. Only jobs already 7 days unconfirmed on the day of the run, and jobs of sources with no successful read for 78 hours, are included. Superseded copies are judged at the time of the run. Caps, the guard and the brake are ignored. `unknown` counts due jobs that have no verdict yet.

Each entry of `projection` is what one first live run on that day would remove and hide. For the days after switch-on, use `following`.

```sql
-- name: projection
WITH p AS (
  SELECT day, simulation -> 'projection' AS proj, (counts ->> 'open_jobs')::int AS open_jobs
    FROM job_check_days
   WHERE mode = 'report' AND simulation ? 'projection'
   ORDER BY day DESC LIMIT 1
),
e AS (
  SELECT day, open_jobs, 'next days' AS kind, x FROM p, jsonb_array_elements(proj -> 'days') x
  UNION ALL
  SELECT day, open_jobs, 'planned switch-on', proj -> 'switch_on' FROM p
),
t AS (
  SELECT day AS projected_on, kind, (x ->> 'day')::date AS switch_on_day,
         (x ->> 'removed')::int AS removed, (x ->> 'hidden')::int AS hidden,
         (x ->> 'removed')::int + (x ->> 'hidden')::int AS total,
         coalesce((x ->> 'unknown')::int, 0) AS unknown, open_jobs
    FROM e
)
SELECT projected_on, kind, switch_on_day, removed, hidden, total, unknown,
       greatest(40, open_jobs * 15 / 1000) AS brake_day,
       ceil(total * 1.1)::int AS first_day_allowance,
       open_jobs * 25 / 100 AS allowance_ceiling
  FROM t
 ORDER BY kind, switch_on_day;
```

Per source for the planned switch-on day. For another day, replace `proj -> 'switch_on'` with `proj -> 'days' -> 0` (or `1`, `2`).

```sql
-- name: switch_on
WITH p AS (
  SELECT simulation -> 'projection' AS proj, per_source
    FROM job_check_days
   WHERE mode = 'report' AND simulation ? 'projection'
   ORDER BY day DESC LIMIT 1
),
t AS (SELECT proj, proj -> 'switch_on' AS x, per_source FROM p)
SELECT (x ->> 'day')::date AS switch_on_day, v.key AS source_id, s.org_name, s.status,
       coalesce(proj -> 'systems' ->> v.key, per_source -> v.key ->> 'system') AS system,
       (v.value ->> 'removed')::int AS removed,
       (v.value ->> 'hidden')::int AS hidden
  FROM t
 CROSS JOIN jsonb_each(x -> 'per_source') v
  LEFT JOIN sources s ON s.id = v.key::uuid
 ORDER BY (v.value ->> 'removed')::int + (v.value ->> 'hidden')::int DESC, 3;
```

### The days after switch-on

Switch-on day and the three days after it, assuming the rule goes live on 13 January 2027, the constant `SWITCH_ON_DAY` in `apps/backend/contracts/job_check_report.py`. If switch-on moves to another date, a pull request must move that constant first; the next report run then projects the new date. Until then, `projection` still shows only the three days after the day of the run, and a run on the day before the new date gives its figures under `next days`. Each later day carries forward what the earlier ones removed and hid. A job hidden when already past 30 days expires the next day. `allowance` is the busiest day's total plus 10%, the figure for an allowance covering these days. If it exceeds `allowance_ceiling`, the busiest day cannot pass in one run.

```sql
-- name: following
WITH p AS (
  SELECT day, simulation -> 'projection' AS proj, (counts ->> 'open_jobs')::int AS open_jobs
    FROM job_check_days
   WHERE mode = 'report' AND simulation -> 'projection' ? 'following'
   ORDER BY day DESC LIMIT 1
),
e AS (
  SELECT day, open_jobs, proj -> 'switch_on' AS x FROM p
  UNION ALL
  SELECT day, open_jobs, x FROM p, jsonb_array_elements(proj -> 'following') x
),
t AS (
  SELECT day AS projected_on, (x ->> 'day')::date AS run_day,
         (x ->> 'removed')::int AS removed, (x ->> 'hidden')::int AS hidden,
         (x ->> 'removed')::int + (x ->> 'hidden')::int AS total,
         coalesce((x ->> 'unknown')::int, 0) AS unknown, open_jobs
    FROM e
)
SELECT projected_on, run_day, removed, hidden, total, unknown,
       greatest(40, open_jobs * 15 / 1000) AS brake_day,
       max(total) OVER () AS busiest,
       ceil(max(total) OVER () * 1.1)::int AS allowance,
       open_jobs * 25 / 100 AS allowance_ceiling
  FROM t
 ORDER BY run_day;
```

```sql
-- name: following_sources
WITH p AS (
  SELECT simulation -> 'projection' AS proj
    FROM job_check_days
   WHERE mode = 'report' AND simulation -> 'projection' ? 'following'
   ORDER BY day DESC LIMIT 1
),
e AS (
  SELECT proj, proj -> 'switch_on' AS x FROM p
  UNION ALL
  SELECT proj, x FROM p, jsonb_array_elements(proj -> 'following') x
)
SELECT (x ->> 'day')::date AS run_day, v.key AS source_id, s.org_name, s.status,
       proj -> 'systems' ->> v.key AS system,
       (v.value ->> 'removed')::int AS removed,
       (v.value ->> 'hidden')::int AS hidden
  FROM e
 CROSS JOIN jsonb_each(x -> 'per_source') v
  LEFT JOIN sources s ON s.id = v.key::uuid
 ORDER BY 1, (v.value ->> 'removed')::int + (v.value ->> 'hidden')::int DESC, 3;
```

### Systems to consider for graduation

Not a pass criterion. Propose graduating an unvalidated system, or a check for UN Careers, when it has 10 or more can't-tell jobs in a week.

```sql
-- name: cant_tell_systems
SELECT e ->> 'system' AS system, count(DISTINCT e ->> 'id') AS cant_tell_jobs,
       count(DISTINCT e ->> 'id') >= 10 AS propose
  FROM job_check_days d, jsonb_array_elements(d.pending) e
 WHERE d.day > (SELECT max(day) FROM job_check_days) - 7
   AND e ->> 'verdict' = 'unknown'
   AND NOT coalesce((e ->> 'validated')::boolean, true)
 GROUP BY 1
 ORDER BY 2 DESC, 1;
```

## Undo

1. Put the rule on `hold` with the override above, or by pull request.
2. To reverse a bad day, use the one-off statement below with its own owner approval.
3. Returning to D-7, including by reverting code, needs its own approved pull request. The column and table can stay. Dropping them is described in `infra/migrations/held/README.md`.

### Reversing one day

Replace `'YYYY-MM-DD'` with the UTC day. Left unchanged, the statement fails. To reverse several days, start with the latest. Records are kept for 90 days.

Each job in that day's `applied` list returns to its prior state only if it is still exactly as the run left it, its deadline has not passed and its source is active or paused. A job seen, checked, edited by an admin or expired since then is skipped.

A later check that only recorded a can't-tell verdict updates `last_checked_at` and `link_status` and is absent from that day's `applied` list. Undoing latest-first therefore skips such a job. To reverse it, compare `undo_preview` with the day's `applied` list and write a separate, approved statement for those ids.

First list what would change:

```sql
-- name: undo_preview
WITH a AS (
  SELECT e FROM job_check_days d, jsonb_array_elements(d.applied) AS e
   WHERE d.day = 'YYYY-MM-DD' AND d.mode = 'live'
)
SELECT j.id, a.e ->> 'action' AS action, s.org_name
  FROM a, jobs j, sources s
 WHERE true
     AND j.id = (a.e ->> 'id')::uuid
     AND s.id = j.source_id AND s.status IN ('active', 'paused')
     AND (j.deadline IS NULL OR j.deadline >= (now() AT TIME ZONE 'UTC')::date)
     AND j.status IS NOT DISTINCT FROM (a.e -> 'after' ->> 'status')
     AND j.expired_at IS NOT DISTINCT FROM (a.e -> 'after' ->> 'expired_at')::timestamptz
     AND j.deleted_at IS NOT DISTINCT FROM (a.e -> 'after' ->> 'deleted_at')::timestamptz
     AND j.deleted_by IS NOT DISTINCT FROM (a.e -> 'after' ->> 'deleted_by')
     AND j.deletion_reason IS NOT DISTINCT FROM (a.e -> 'after' ->> 'deletion_reason')
     AND j.last_seen_at IS NOT DISTINCT FROM (a.e -> 'after' ->> 'last_seen_at')::timestamptz
     AND j.last_confirmed_at IS NOT DISTINCT FROM (a.e -> 'after' ->> 'last_confirmed_at')::timestamptz
     AND j.last_checked_at IS NOT DISTINCT FROM (a.e -> 'after' ->> 'last_checked_at')::timestamptz
     AND j.link_status IS NOT DISTINCT FROM (a.e -> 'after' ->> 'link_status')
 ORDER BY 2, 3, 1;
```

Then, with approval, run this as a login that may write to `jobs` and `catalogue_signals`. It is one statement, so it applies wholly or not at all, and it returns the jobs it changed. Running it again changes nothing.

```sql
-- name: undo
WITH a AS (
  SELECT e FROM job_check_days d, jsonb_array_elements(d.applied) AS e
   WHERE d.day = 'YYYY-MM-DD' AND d.mode = 'live'
),
undone AS (
UPDATE jobs j
   SET
       status = (a.e -> 'prior' ->> 'status'),
       expired_at = (a.e -> 'prior' ->> 'expired_at')::timestamptz,
       deleted_at = (a.e -> 'prior' ->> 'deleted_at')::timestamptz,
       deleted_by = (a.e -> 'prior' ->> 'deleted_by'),
       deletion_reason = (a.e -> 'prior' ->> 'deletion_reason'),
       last_confirmed_at = (a.e -> 'prior' ->> 'last_confirmed_at')::timestamptz,
       last_checked_at = (a.e -> 'prior' ->> 'last_checked_at')::timestamptz,
       link_status = (a.e -> 'prior' ->> 'link_status')
  FROM a, sources s
 WHERE true
     AND j.id = (a.e ->> 'id')::uuid
     AND s.id = j.source_id AND s.status IN ('active', 'paused')
     AND (j.deadline IS NULL OR j.deadline >= (now() AT TIME ZONE 'UTC')::date)
     AND j.status IS NOT DISTINCT FROM (a.e -> 'after' ->> 'status')
     AND j.expired_at IS NOT DISTINCT FROM (a.e -> 'after' ->> 'expired_at')::timestamptz
     AND j.deleted_at IS NOT DISTINCT FROM (a.e -> 'after' ->> 'deleted_at')::timestamptz
     AND j.deleted_by IS NOT DISTINCT FROM (a.e -> 'after' ->> 'deleted_by')
     AND j.deletion_reason IS NOT DISTINCT FROM (a.e -> 'after' ->> 'deletion_reason')
     AND j.last_seen_at IS NOT DISTINCT FROM (a.e -> 'after' ->> 'last_seen_at')::timestamptz
     AND j.last_confirmed_at IS NOT DISTINCT FROM (a.e -> 'after' ->> 'last_confirmed_at')::timestamptz
     AND j.last_checked_at IS NOT DISTINCT FROM (a.e -> 'after' ->> 'last_checked_at')::timestamptz
     AND j.link_status IS NOT DISTINCT FROM (a.e -> 'after' ->> 'link_status')
RETURNING j.id, a.e ->> 'action' AS action, j.deleted_at IS NULL AS visible
),
signal AS (
INSERT INTO catalogue_signals (origin, changed, expired_ids, updated_ids)
SELECT 'daily_pass', true,
       coalesce(array_agg(id) FILTER (WHERE action = 'restore'), '{}'),
       coalesce(array_agg(id) FILTER (WHERE action IN ('expire', 'hide') AND visible), '{}')
  FROM undone
HAVING count(*) FILTER (WHERE action = 'restore'
                           OR (action IN ('expire', 'hide') AND visible)) > 0
)
SELECT id, action FROM undone ORDER BY action, id;
```

The statement also queues one `daily_pass` catalogue signal, so the website refreshes search and notifies search engines. Only jobs that end up visible are announced as updated. An expired job that returns to hidden stays out of search. In the split setup this happens within a minute. If the crawler cutover has been undone, restart the website with `lightsail_units.sh apply` to pick it up.

The day's row in `job_check_days` stays as it was, so its ordinary removals still count toward the seven-day brake for six days.
