# Held migrations (T1-05 / W-70)

Files in this directory are **not** applied by `migrate.py apply` or by Lightsail deploy.

| File | Why held |
|---|---|
| `c1_jobs_source_id_index_rollback.sql` | Rollback companion for C-1; forward file is under `infra/migrations/` and `[active]`. `DROP INDEX CONCURRENTLY` (psql only, no `BEGIN`/`COMMIT`). Never listed in the manifest |
| `c3_jobs_tsv_trigger_columns_rollback.sql` | Rollback companion for C-3; forward file is under `infra/migrations/` and `[active]`. Restores `jobs_tsv_trigger` to `BEFORE INSERT OR UPDATE` on every column (`CREATE OR REPLACE TRIGGER` in place, one transaction). Never listed in the manifest |
| `s2_safety_tables_rollback.sql` | Rollback companion for S-2; forward file is under `infra/migrations/` and `[active]`. `DROP TABLE IF EXISTS` for `crawl_requests`, `catalogue_signals` and `scheduler_lease` in one transaction (5 s lock timeout); a running process then finds no lease table at its next renewal and runs the scheduler without a lease, as before S-2. Rolling back also needs a PR that moves the forward file back to `held/` and `[held]` and removes the three tables from `02_grants.sql`, and the tracking-row delete before any re-promote. Never listed in the manifest |
| `t204_us_state_rollback.sql` | Rollback companion for T2-04; forward file is under `infra/migrations/` and `[active]` (PR2). Never listed in the manifest |
| `t206_consecutive_empty_rollback.sql` | Rollback companion for T2-06; forward file is under `infra/migrations/` and `[active]`. Never listed in the manifest |
| `t208_apply_link_health_rollback.sql` | Rollback companion for T2-08 PR1; forward file is under `infra/migrations/` and `[active]`. Never listed in the manifest |
| `w69_d7_first_seen_rollback.sql` | Rollback companion for W-69 / D-7; never listed in the manifest |

**Promoted (no longer held):** `gate8_organisations.sql` (#560; applied 17 Dec 2026); `gate8_organisation_foreign_keys.sql` (#564; merge/deploy applies when `AIDJOBS_MIGRATE_DB_URL` is set — see `docs/architecture/t2-05-gate8-fk-promote-2026-12-17.md`); `c1_jobs_source_id_index.sql` (C-1 promote, owner approved 27 Dec 2026; held by #623; the deploy's `migrate.py apply` builds `idx_jobs_source_id` `CONCURRENTLY` once, in `[active]` order); `s2_safety_tables.sql` (S-2 promote, owner approved 27 Dec 2026; held by #628). The deploy's `migrate.py apply` creates `scheduler_lease`, `catalogue_signals` and `crawl_requests` once, in `[active]` order, with the master database user (production's migrate URL; `aidjobs_migrate` lacks REFERENCES on `sources` and `crawl_logs`). Merge it at a quiet time: the foreign keys briefly lock writes to `sources` and `crawl_logs` (5 s lock timeout). The deploy's restart comes after the apply, so the new process finds the table; then check that the `crawl_scheduler` row appears in `scheduler_lease` and renews about every 60 s (a process looks for the table once, at startup: if the tables are ever created another way, restart the backend service by hand). The same PR added the three tables to `infra/roles/02_grants.sql`; never hand-run that file before this promote is merged and applied. And `c3_jobs_tsv_trigger_columns.sql` (C-3 promote, owner approved 27 Dec 2026; held by #627; the deploy's `migrate.py apply` narrows `jobs_tsv_trigger` once, last in `[active]`).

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
