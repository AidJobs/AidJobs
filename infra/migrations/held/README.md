# Held migrations (T1-05 / W-70)

Files in this directory are **not** applied by `migrate.py apply` or by Lightsail deploy.

| File | Why held |
|---|---|
| `c1_jobs_source_id_index_rollback.sql` | Rollback companion for C-1; forward file is under `infra/migrations/` and `[active]`. `DROP INDEX CONCURRENTLY` (psql only, no `BEGIN`/`COMMIT`). Never listed in the manifest |
| `c3_jobs_tsv_trigger_columns_rollback.sql` | Rollback companion for C-3; forward file is under `infra/migrations/` and `[active]`. Restores `jobs_tsv_trigger` to `BEFORE INSERT OR UPDATE` on every column (`CREATE OR REPLACE TRIGGER` in place, one transaction). Never listed in the manifest |
| `pjc_job_check_rollback.sql` | Rollback companion for the per-job check; forward file is under `infra/migrations/` and `[active]`. Drops `job_check_days` and `jobs.last_confirmed_at` in one transaction (5 s lock timeout). Roll back in the order given under "Per-job check rollback" below: put the rule on hold or off first and wait for both units to restart, then take the code off the table, then run this file, and delete the tracking row before any re-promote. Never listed in the manifest |
| `r3_jobs_content_digest_rollback.sql` | Rollback companion for R-3; forward file is under `infra/migrations/` and `[active]`. Drops `r3_jobs_content_digest_trigger`, `jobs_content_digest_update()` and `jobs.content_digest` in one transaction (5 s lock timeout); a running backend's next catalogue pass finds no trigger and runs the full pass, as before R-3. Roll back in the order given under "R-3 rollback" below: revert first and wait for that deploy to finish, then run this file, and delete the tracking row before any re-promote. Never listed in the manifest |
| `s2_safety_tables_rollback.sql` | Rollback companion for S-2; forward file is under `infra/migrations/` and `[active]`. `DROP TABLE IF EXISTS` for `crawl_requests`, `catalogue_signals` and `scheduler_lease` in one transaction (5 s lock timeout); a running process then finds no lease table at its next renewal and runs the scheduler without a lease, as before S-2. Rolling back also needs a PR that moves the forward file back to `held/` and `[held]` and removes the three tables from `02_grants.sql`, and the tracking-row delete before any re-promote. Never listed in the manifest |
| `t204_us_state_rollback.sql` | Rollback companion for T2-04; forward file is under `infra/migrations/` and `[active]` (PR2). Once R-3 is applied, roll back R-3 first (see "R-3 rollback" below): `r3_jobs_content_digest_trigger` depends on `jobs.us_state`, so dropping that column fails while the trigger exists. Never listed in the manifest |
| `t206_consecutive_empty_rollback.sql` | Rollback companion for T2-06; forward file is under `infra/migrations/` and `[active]`. Never listed in the manifest |
| `t208_apply_link_health_rollback.sql` | Rollback companion for T2-08 PR1; forward file is under `infra/migrations/` and `[active]`. Never listed in the manifest |
| `lp_lasting_pause_rollback.sql` | Rollback companion for lasting pause; forward file is under `infra/migrations/` and `[active]`. Drops `sources.lasting_pause`. Never listed in the manifest |
| `w69_d7_first_seen_rollback.sql` | Rollback companion for W-69 / D-7; never listed in the manifest |

**Promoted (no longer held):** `gate8_organisations.sql` (#560; applied 17 Dec 2026); `gate8_organisation_foreign_keys.sql` (#564; merge/deploy applies when `AIDJOBS_MIGRATE_DB_URL` is set — see `docs/architecture/t2-05-gate8-fk-promote-2026-12-17.md`); `c1_jobs_source_id_index.sql` (C-1 promote, owner approved 27 Dec 2026; held by #623; the deploy's `migrate.py apply` builds `idx_jobs_source_id` `CONCURRENTLY` once, in `[active]` order); `s2_safety_tables.sql` (S-2 promote, owner approved 27 Dec 2026; held by #628). The deploy's `migrate.py apply` creates `scheduler_lease`, `catalogue_signals` and `crawl_requests` once, in `[active]` order, with the master database user (production's migrate URL; `aidjobs_migrate` lacks REFERENCES on `sources` and `crawl_logs`). Merge it at a quiet time: the foreign keys briefly lock writes to `sources` and `crawl_logs` (5 s lock timeout). The deploy's restart comes after the apply, so the new process finds the table; then check that the `crawl_scheduler` row appears in `scheduler_lease` and renews about every 60 s (a process looks for the table once, at startup: if the tables are ever created another way, restart the backend service by hand). The same PR added the three tables to `infra/roles/02_grants.sql`; never hand-run that file before this promote is merged and applied. `c3_jobs_tsv_trigger_columns.sql` (C-3 promote, owner approved 27 Dec 2026; held by #627; the deploy's `migrate.py apply` narrows `jobs_tsv_trigger` once, in `[active]` order). `r3_jobs_content_digest.sql` (R-3 promote, built with owner approval 29 Dec 2026; held by #643; merging it needs a named production-apply approval). The deploy's `migrate.py apply` adds an empty `jobs.content_digest` and `r3_jobs_content_digest_trigger` (`BEFORE INSERT OR UPDATE OF` the covered columns and `content_digest`, every writer) once, after C-3; the trigger keeps an MD5 of the columns the catalogue reads. No row writes: existing rows stay NULL and the catalogue pass computes their digest while reading until the backfill below. And `pjc_job_check.sql` (per-job check promote; merging it needs a named production-apply approval after a backup). The deploy's `migrate.py apply` adds an empty `jobs.last_confirmed_at` and the table `job_check_days` once, last in `[active]`. No row writes. With `MODE = "report"` in `apps/backend/contracts/job_check_mode.py`, the report-only week then starts at the next 00:01 UTC run and writes only `job_check_days`, plus the temporary `crawl_locks` row that plan section 8.4 requires while a Sites engine host is checked. The same PR added `job_check_days` to `infra/roles/02_grants.sql`; never hand-run that file before this promote is merged and applied.

To promote a held migration: move it to `infra/migrations/`, add its name under `[active]` in `manifest.txt` (in order), remove it from `[held]`, open a PR, and get a separate production-apply approval (and migrate role if not yet created).

## C-3: checks before the production apply (hard stops)

**Run read-only on production on 27 December 2026 for the C-3 promote PR, both passing** (one trigger row, exactly the expected definition; 0 stale rows). The output is in the promote PR's body. Run both again right before merging it; the merge's deploy applies the file.

Before C-3 is applied, every `UPDATE` of a job recomputes `search_tsv`, so a stale or NULL value heals on the next crawl's sighting. After `c3_jobs_tsv_trigger_columns.sql`, only a write to `title`, `org_name`, `description_snippet` or `mission_tags` does, so a stale row would stay stale. Run both checks read-only on production, record the output, and do not merge the promote PR unless both pass.

1. **The trigger is still the baseline's.** The rollback file restores exactly this definition, so it must be what production has now:

   ```sql
   SELECT tgname, pg_get_triggerdef(oid) FROM pg_trigger
    WHERE tgrelid = 'public.jobs'::regclass AND NOT tgisinternal;
   ```

   Expected: one row, `jobs_tsv_trigger | CREATE TRIGGER jobs_tsv_trigger BEFORE INSERT OR UPDATE ON public.jobs FOR EACH ROW EXECUTE FUNCTION jobs_tsv_update()` (the function prints as `public.jobs_tsv_update()` when `public` is not on the session's `search_path`). Anything else, or another trigger on `jobs`, is a stop: report it, do not apply.

2. **No row's `search_tsv` differs from what the function would compute** (the same expression as `jobs_tsv_update()` in `infra/schema_baseline.sql`):

   ```sql
   SELECT count(*) FROM public.jobs
    WHERE search_tsv IS DISTINCT FROM (
          setweight(to_tsvector('english', COALESCE(title, '')), 'A') ||
          setweight(to_tsvector('english', COALESCE(org_name, '')), 'B') ||
          setweight(to_tsvector('english', COALESCE(description_snippet, '')), 'C') ||
          setweight(to_tsvector('english', COALESCE(array_to_string(mission_tags, ' '), '')), 'D'));
   ```

   Expected: `0`. **Any other number is a hard stop.** Either stop and report, or, only with its own named owner approval (it is a write to the jobs database), run this backfill first, then repeat the count (it must be `0`) before applying:

   ```sql
   BEGIN;
   SET LOCAL lock_timeout = '5s';
   UPDATE public.jobs SET title = title
    WHERE search_tsv IS DISTINCT FROM (
          setweight(to_tsvector('english', COALESCE(title, '')), 'A') ||
          setweight(to_tsvector('english', COALESCE(org_name, '')), 'B') ||
          setweight(to_tsvector('english', COALESCE(description_snippet, '')), 'C') ||
          setweight(to_tsvector('english', COALESCE(array_to_string(mission_tags, ' '), '')), 'D'));
   -- expect UPDATE <the count above>; title is unchanged, only the trigger refills search_tsv
   COMMIT;
   ```

   `SET title = title` changes no value. It names a search column, so the trigger fires and recomputes `search_tsv`, before and after the narrowing alike.

Also right before merging (read-only; not hard stops, but each one avoids a failed deploy):

3. **The file's function guard passes** (the same comparison as the guard in `c3_jobs_tsv_trigger_columns.sql`; expected `t`). If `f`, the apply would refuse: stop and report.

   ```sql
   SELECT (SELECT regexp_replace(prosrc, '\s+', '', 'g') FROM pg_proc
            WHERE oid = 'public.jobs_tsv_update()'::regprocedure)
          IS NOT DISTINCT FROM 'BEGINNEW.search_tsv:=setweight(to_tsvector(''english'',COALESCE(NEW.title,'''')),''A'')||setweight(to_tsvector(''english'',COALESCE(NEW.org_name,'''')),''B'')||setweight(to_tsvector(''english'',COALESCE(NEW.description_snippet,'''')),''C'')||setweight(to_tsvector(''english'',COALESCE(array_to_string(NEW.mission_tags,''''),'''')),''D'');RETURNNEW;END;';
   ```

4. **No long transaction is open** (expected: no rows, or only short crawl saves). The change waits at most 5 s for writers on `jobs`; a longer one makes the apply fail (safely).

   ```sql
   SELECT pid, usename, state, now()-xact_start AS age, left(query,80) FROM pg_stat_activity
    WHERE datname = current_database() AND xact_start < now() - interval '15 seconds';
   ```

If the apply fails anyway (lock timeout or guard), its transaction rolls back: the old trigger stays, no tracking row is written, and the deploy stops before the restart, so the old process keeps serving. After a lock timeout, re-run the Deploy Lightsail workflow at a quieter time.

After the apply, run check 2 again (expected `0`), and the `pg_trigger` query (now `BEFORE INSERT OR UPDATE OF title, org_name, description_snippet, mission_tags`).

## R-3: checks before the production apply

**Run read-only on production on 29 December 2026 (00:39 and 02:06 UTC) for the R-3 promote PR, all passing.** The output is in the promote PR's body. Run them again right before merging it; the merge's deploy applies the file.

1. **Only the C-3 trigger is on `jobs`.** The R-3 trigger fires only on updates that name a covered column, so another BEFORE row trigger could change one unseen. The migration refuses any other BEFORE row trigger, and the catalogue pass stays on full passes if one appears or `jobs_tsv_update()` differs from the C-3 body (C-3 check 3 above).

   ```sql
   SELECT tgname, pg_get_triggerdef(oid) FROM pg_trigger
    WHERE tgrelid = 'public.jobs'::regclass AND NOT tgisinternal;
   ```

   Expected: one row, `jobs_tsv_trigger` on `BEFORE INSERT OR UPDATE OF title, org_name, description_snippet, mission_tags`. Anything else is a stop. Also run C-3 check 3 (expected `t`), and confirm the trigger is enabled (expected one row, `jobs_tsv_trigger | O`):

   ```sql
   SELECT tgname, tgenabled FROM pg_trigger
    WHERE tgrelid = 'public.jobs'::regclass AND NOT tgisinternal;
   ```

2. **The names are free** (expected `0` and NULL):

   ```sql
   SELECT count(*) FROM pg_attribute
    WHERE attrelid = 'public.jobs'::regclass AND attname = 'content_digest' AND NOT attisdropped;
   SELECT to_regprocedure('public.jobs_content_digest_update()');
   ```

3. **No transaction is in the way.** `ADD COLUMN` takes a brief ACCESS EXCLUSIVE lock on `jobs` and waits at most 5 s. Right before merging, no session may be idle in transaction and no transaction may be older than about 3 s (expected: no rows). Run it as the master database user, so other sessions' states are visible. If rows come back, wait and run it again until it is clear.

   ```sql
   SELECT pid, usename, state, now()-xact_start AS age, left(query,80) FROM pg_stat_activity
    WHERE datname = current_database() AND pid <> pg_backend_pid()
      AND (state LIKE 'idle in transaction%' OR xact_start < now() - interval '3 seconds');
   ```

4. **R-3 has not been applied yet** (expected `0`):

   ```sql
   SELECT count(*) FROM public.aidjobs_schema_migrations
    WHERE filename = 'r3_jobs_content_digest.sql';
   ```

5. **All 15 covered columns exist** (expected `none`; a missing one makes the apply refuse):

   ```sql
   SELECT coalesce(string_agg(c, ', '), 'none') AS missing_columns
     FROM unnest(ARRAY['title', 'org_name', 'location_raw', 'country_iso', 'us_state', 'is_remote', 'deadline', 'apply_url', 'source_id', 'organisation_id', 'description', 'contract_type', 'advert_language', 'status', 'deleted_at']) AS c
    WHERE NOT EXISTS (
          SELECT 1 FROM pg_attribute a
           WHERE a.attrelid = 'public.jobs'::regclass AND a.attname = c AND NOT a.attisdropped);
   ```

6. **`aidjobs_app` has table-level grants on `jobs`**, which cover the new column (expected `t | t | t`):

   ```sql
   SELECT has_table_privilege('aidjobs_app', 'public.jobs', 'SELECT') AS can_select,
          has_table_privilege('aidjobs_app', 'public.jobs', 'INSERT') AS can_insert,
          has_table_privilege('aidjobs_app', 'public.jobs', 'UPDATE') AS can_update;
   ```

If the apply fails anyway (lock timeout or guard), its transaction rolls back: no column, function or trigger is left, no tracking row is written, and the deploy stops before the restart, so the old process keeps serving. After a lock timeout, re-run the Deploy Lightsail workflow at a quieter time. After any failed deploy, first check read-only whether `jobs.content_digest` exists, as "R-3 rollback" below describes.

`ci.yml` asserts both triggers on `jobs` after the apply, and the ownership test schema (`tests/test_crawl_ownership.py`) applies R-3 after `t204_us_state.sql` and C-3. The backend looks for the column once per process; the deploy's restart after the apply finds it. After the apply, the backend log shows `[catalogue_incremental] full rebuild of ...` on the first pass and `... changed and ... removed of ... open jobs` on the next.

**Later triggers on `jobs`:** any new trigger on `jobs` must be reviewed against R-3. A trigger that changes a covered column could leave `content_digest` stale, and an unknown BEFORE row trigger turns the change-only path off.

**Backfill (a later named step after the promote; not part of the promote PR; described only, not run; its own owner approval, a write to the jobs database):** rows saved before the apply keep a NULL digest until they change. The pass computes their digest while reading, so nothing is stale, but that hashing costs about 460 ms against 49 ms for 5,000 rows on each pass. Run it after the apply as its own step, in batches at a quiet time:

```sql
UPDATE public.jobs SET content_digest = ''
 WHERE id IN (SELECT id FROM public.jobs WHERE content_digest IS NULL ORDER BY id LIMIT 500);
```

Repeat until `UPDATE 0`. The trigger replaces `''` with the real digest; no other column changes.

## R-3 rollback

Each step needs owner approval.

**After any failed deploy**, first check read-only whether `jobs.content_digest` exists:

```sql
SELECT count(*) FROM pg_attribute
 WHERE attrelid = 'public.jobs'::regclass AND attname = 'content_digest' AND NOT attisdropped;
```

- `1`: R-3 is applied. The deploy may have failed after the apply (at `check`, the restart or the health check), or after the SQL committed but before its tracking row was written. Follow the "After R-3 is applied" steps below.
- `0`: R-3 is not applied, and there is nothing in the database to undo. If the deploy is not retried, revert the promote commit so later deploys stop trying to apply R-3.

**After R-3 is applied**, roll back in this order:

1. **Revert the promote first.** Open and merge a PR that moves `r3_jobs_content_digest.sql` back to `held/` and `[held]` (a revert of the promote PR), and **wait for its deploy to finish**. The restart does not remove the trigger: the backend still finds the column, so between this step and step 2 it keeps using the change-only pass. `check` ignores tracking rows whose file is not under `infra/migrations/`.
2. **Run the rollback file** on the server as `ubuntu` through the runner's psql helper. It reads `AIDJOBS_MIGRATE_DB_URL` from `apps/backend/.env` and never prints it:

   ```text
   cd ~/AidJobs/apps/backend && .venv/bin/python -c "import importlib.util as u; s=u.spec_from_file_location('m','scripts/migrate.py'); m=u.module_from_spec(s); s.loader.exec_module(m); assert m.migrate_url(), 'migrate URL unset'; m._run_psql_file(m.migrate_url(), m.HELD_DIR / 'r3_jobs_content_digest_rollback.sql')"; echo "rollback exit $?"
   ```

   The helper prints nothing on success. Confirm that the command prints `rollback exit 0`; any other exit code is a stop. Then confirm read-only that both the trigger and the column are gone: R-3 check 1 above shows only `jobs_tsv_trigger`, and R-3 check 2 shows `0` for `content_digest` and NULL for the function. The running backend's next catalogue pass is a full one.
3. **Before any re-promote, delete the tracking row** (a data write with its own named approval):

   ```sql
   DELETE FROM public.aidjobs_schema_migrations WHERE filename = 'r3_jobs_content_digest.sql';
   ```

   If the row stays and the same file is re-promoted, `apply` silently skips it and `check` stays clean. If an edited file is re-promoted, `apply` and `check` refuse the checksum mismatch and every later deploy stops. Without a re-promote the row is harmless.

**Emergency:** if the trigger breaks job writes, run step 2 first (with owner approval) and keep the tracking row, which stops a deploy from applying R-3 again. Do the revert in step 1 afterwards, and step 3 only once that deploy has finished and a re-promote is planned. If R-3 check 4 shows no tracking row, nothing stops the next deploy from applying R-3 again, so do the revert in step 1 straight away.

**T2-04:** rolling back T2-04 requires rolling back R-3 first. `t204_us_state_rollback.sql` drops `jobs.us_state`, and `r3_jobs_content_digest_trigger` depends on that column (`UPDATE OF ... us_state`), so PostgreSQL refuses the drop while the trigger exists. Do not use `CASCADE`.

## Per-job check: checks before the production apply

**Run these again read-only on production right before merging the promote pull request; the merge's deploy applies the file.** With `MODE = "report"` in `apps/backend/contracts/job_check_mode.py`, the report-only week then starts at the next 00:01 UTC run. A deploy after that day's mail records the day as skipped (`late`), which does not use up a report day.

Run these read-only on production and record the output in the promote pull request. Any other answer is a stop.

1. **A fresh backup exists** and its size and time are recorded (`scripts/backup-aws-db.ps1`, `scripts/backup-aws-db-check.ps1`).

2. **The names are free and the file has not been applied** (expected `0 | NULL | 0`):

   ```sql
   SELECT (SELECT count(*) FROM pg_attribute
            WHERE attrelid = 'public.jobs'::regclass AND attname = 'last_confirmed_at'
              AND NOT attisdropped) AS has_column,
          to_regclass('public.job_check_days') AS has_table,
          (SELECT count(*) FROM public.aidjobs_schema_migrations
            WHERE filename = 'pjc_job_check.sql') AS tracked;
   ```

3. **The columns the run reads exist** (expected `none`):

   ```sql
   SELECT coalesce(string_agg(t || '.' || c, ', '), 'none') AS missing_columns
     FROM (VALUES ('jobs', 'last_seen_at'), ('jobs', 'created_at'), ('jobs', 'last_checked_at'),
                  ('jobs', 'link_status'), ('jobs', 'expired_at'), ('jobs', 'deleted_at'),
                  ('jobs', 'deleted_by'), ('jobs', 'deletion_reason'), ('jobs', 'deadline'),
                  ('crawl_logs', 'run_kind'), ('crawl_logs', 'counted'), ('crawl_logs', 'expired'),
                  ('crawl_locks', 'locked_at'), ('crawl_health_mail', 'attempted_on'),
                  ('catalogue_signals', 'updated_ids')) AS need(t, c)
    WHERE NOT EXISTS (
          SELECT 1 FROM pg_attribute a
           WHERE a.attrelid = to_regclass('public.' || t) AND a.attname = c
             AND NOT a.attisdropped);
   ```

4. **Both roles exist and `aidjobs_app` has table-level grants on `jobs`**, which cover the new column (expected `t | t | t`):

   ```sql
   SELECT has_table_privilege('aidjobs_app', 'public.jobs', 'SELECT') AS can_select,
          has_table_privilege('aidjobs_app', 'public.jobs', 'UPDATE') AS can_update,
          has_table_privilege('aidjobs_readonly', 'public.jobs', 'SELECT') AS readonly_select;
   ```

5. **Only the C-3 and R-3 triggers are on `jobs`** (R-3 check 1 above; expected `jobs_tsv_trigger` and `r3_jobs_content_digest_trigger`). This file adds no trigger.

6. **The selection and the outage gate give sensible numbers.** Run `contracts.job_check_select.preview` as `docs/runbooks/per-job-check.md` describes. A failing gate is not a hard stop, but every report day it fails is lost, so find the cause first.

7. **The override is off.** `AIDJOBS_JOB_CHECK_HOLD` left in `apps/backend/.env` keeps the week from starting. Check it without printing `.env` (expected `0`):

   ```bash
   grep -cE '^[[:space:]]*(export[[:space:]]+)?AIDJOBS_JOB_CHECK_HOLD=' ~/AidJobs/apps/backend/.env
   ```

8. **No transaction is in the way** right before merging (R-3 check 3 above). `ADD COLUMN` takes a brief ACCESS EXCLUSIVE lock on `jobs` and waits at most 5 s. Merge away from 00:00–01:00 UTC.

If the apply fails, its transaction rolls back and the deploy stops before the restart. After a lock timeout, re-run Deploy Lightsail at a quieter time.

After the apply: check 2 shows `1 | job_check_days | 1`, and this shows `t | t | t | t | t | f`:

```sql
SELECT has_table_privilege('aidjobs_app', 'public.job_check_days', 'SELECT'),
       has_table_privilege('aidjobs_app', 'public.job_check_days', 'INSERT'),
       has_table_privilege('aidjobs_app', 'public.job_check_days', 'UPDATE'),
       has_table_privilege('aidjobs_app', 'public.job_check_days', 'DELETE'),
       has_table_privilege('aidjobs_readonly', 'public.job_check_days', 'SELECT'),
       has_table_privilege('aidjobs_readonly', 'public.job_check_days', 'INSERT');
```

## Per-job check rollback

Each step needs owner approval. To stop the rule quickly, use the override in `docs/runbooks/per-job-check.md`. The column and table can stay unused.

**After any failed deploy**, run per-job check 2 above. If the column and table are absent there is nothing in the database to undo; revert the promote commit if the deploy is not retried.

**After the file is applied**, roll back in this order:

1. **Put the rule on hold or off.** Set `AIDJOBS_JOB_CHECK_HOLD` on both units as `docs/runbooks/per-job-check.md` describes (that turns `report` into `off` and `live` into `hold`), or merge a pull request that sets `MODE` to `off`. **Wait for both units to restart.** The override is the quick stop; the column and table can stay unused.
2. **Keep what is needed.** The rollback deletes every confirmation and the `applied` lists used to reverse a day. Reverse any bad day first, and take a backup.
3. **Take the code off the table.** Merge a pull request that sets `MODE` to `off` and moves `pjc_job_check.sql` back to `held/` and `[held]`, removing `job_check_days` from `02_grants.sql` and the test lists. **Wait for its deploy to finish and for both units to restart.** `live` and `hold` need the column and table, and a running process remembers that they exist. Leaving `live` or `hold` returns to D-7, which needs its own approval.
4. **Run the rollback file** on the server as `ubuntu` through the runner's psql helper, which never prints the URL:

   ```text
   cd ~/AidJobs/apps/backend && .venv/bin/python -c "import importlib.util as u; s=u.spec_from_file_location('m','scripts/migrate.py'); m=u.module_from_spec(s); s.loader.exec_module(m); assert m.migrate_url(), 'migrate URL unset'; m._run_psql_file(m.migrate_url(), m.HELD_DIR / 'pjc_job_check_rollback.sql')"; echo "rollback exit $?"
   ```

   Expected `rollback exit 0`; anything else is a stop. Per-job check 2 then shows `0 | NULL | 1`. Jobs hidden or expired by the rule stay that way.
5. **Before any re-promote, delete the tracking row** (a data write with its own named approval):

   ```sql
   DELETE FROM public.aidjobs_schema_migrations WHERE filename = 'pjc_job_check.sql';
   ```

   If the row stays, `apply` silently skips the same file and refuses an edited one.
