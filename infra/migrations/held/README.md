# Held migrations (T1-05 / W-70)

Files in this directory are **not** applied by `migrate.py apply` or by Lightsail deploy.

| File | Why held |
|---|---|
| `c1_jobs_source_id_index_rollback.sql` | Rollback companion for C-1; forward file is under `infra/migrations/` and `[active]`. `DROP INDEX CONCURRENTLY` (psql only, no `BEGIN`/`COMMIT`). Never listed in the manifest |
| `c3_jobs_tsv_trigger_columns.sql` / `c3_jobs_tsv_trigger_columns_rollback.sql` | C-3 (tech-debt close-out plan, 26 Dec 2026): `jobs_tsv_trigger` fires on `INSERT OR UPDATE OF title, org_name, description_snippet, mission_tags` (the only columns `jobs_tsv_update()` reads) instead of on every `UPDATE`; `CREATE OR REPLACE TRIGGER` in place, refusing if the function has changed. Needs its own named production-apply approval; then promote the forward file to `[active]` as below. The rollback stays here and is never listed in the manifest |
| `s2_safety_tables.sql` / `s2_safety_tables_rollback.sql` | S-2 (tech-debt close-out plan, lane S): three empty tables, `scheduler_lease`, `catalogue_signals` and `crawl_requests`, with their grants to `aidjobs_app` / `aidjobs_readonly`. One transaction; no row writes. Needs its own named production-apply approval. The apply is one promote PR: it moves the forward file to `[active]` as below **and** adds the three tables to `infra/roles/02_grants.sql` (and the test table lists and CI's table count); re-running `02_grants.sql` after the apply but before that promote revokes the lease's grants and would stop crawling. Apply with the master database user (production's migrate URL), not `aidjobs_migrate`, which lacks REFERENCES on `sources` and `crawl_logs`. Apply at a quiet time: the foreign keys briefly lock writes to `sources` and `crawl_logs` (5 s lock timeout). Then restart the backend service and check that the `crawl_scheduler` row appears in `scheduler_lease` and renews about every 60 s (a running process looked for the table once at startup). Until it is applied, the scheduler lease guard in `orchestrator.start()` finds no table and starts the scheduler as before. The rollback stays here and is never listed in the manifest |
| `t204_us_state_rollback.sql` | Rollback companion for T2-04; forward file is under `infra/migrations/` and `[active]` (PR2). Never listed in the manifest |
| `t206_consecutive_empty_rollback.sql` | Rollback companion for T2-06; forward file is under `infra/migrations/` and `[active]`. Never listed in the manifest |
| `t208_apply_link_health_rollback.sql` | Rollback companion for T2-08 PR1; forward file is under `infra/migrations/` and `[active]`. Never listed in the manifest |
| `w69_d7_first_seen_rollback.sql` | Rollback companion for W-69 / D-7; never listed in the manifest |

**Promoted (no longer held):** `gate8_organisations.sql` (#560; applied 17 Dec 2026), `gate8_organisation_foreign_keys.sql` (#564; merge/deploy applies when `AIDJOBS_MIGRATE_DB_URL` is set — see `docs/architecture/t2-05-gate8-fk-promote-2026-12-17.md`) and `c1_jobs_source_id_index.sql` (C-1 promote, owner approved 27 Dec 2026; held by #623; the deploy's `migrate.py apply` builds `idx_jobs_source_id` `CONCURRENTLY` once, last in `[active]`).

To promote a held migration: move it to `infra/migrations/`, add its name under `[active]` in `manifest.txt` (in order), remove it from `[held]`, open a PR, and get a separate production-apply approval (and migrate role if not yet created).

## C-3: checks before the production apply (hard stops)

Today every `UPDATE` of a job recomputes `search_tsv`, so a stale or NULL value heals on the next crawl's sighting. After `c3_jobs_tsv_trigger_columns.sql`, only a write to `title`, `org_name`, `description_snippet` or `mission_tags` does, so a stale row would stay stale. Run both checks read-only on production, record the output, and do not merge the promote PR unless both pass.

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

After the apply, run check 2 again (expected `0`), and the `pg_trigger` query (now `BEFORE INSERT OR UPDATE OF title, org_name, description_snippet, mission_tags`).
