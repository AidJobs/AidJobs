-- C-1: index jobs.source_id (per-source crawler reads, source health, expiry).
-- HELD: lives under infra/migrations/held/ and is listed under [held], so neither
-- migrate.py apply nor the Lightsail deploy runs it. Production apply needs its own
-- named owner approval (promote to [active] per held/README.md). No row writes.
-- Rollback: held/c1_jobs_source_id_index_rollback.sql (not listed in the manifest).
--
-- psql only, and no BEGIN/COMMIT: CREATE INDEX CONCURRENTLY cannot run inside a
-- transaction block. migrate.py applies files with psql -f outside any transaction.
-- CONCURRENTLY takes SHARE UPDATE EXCLUSIVE, so crawler writes to jobs are never
-- blocked while the index builds. The application must not execute this file.

SET lock_timeout = '30s';

-- A failed CONCURRENTLY build leaves an INVALID index of the same name, which
-- IF NOT EXISTS would then skip. Drop such a leftover first so a re-run heals it.
SELECT EXISTS (
    SELECT 1
    FROM pg_index i
    JOIN pg_class c ON c.oid = i.indexrelid
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public'
      AND c.relname = 'idx_jobs_source_id'
      AND NOT i.indisvalid
) AS c1_invalid_index \gset
\if :c1_invalid_index
DROP INDEX CONCURRENTLY IF EXISTS public.idx_jobs_source_id;
\endif

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_jobs_source_id
    ON public.jobs (source_id);

-- IF NOT EXISTS also skips a same-named index with another definition; refuse that too.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_index i
        JOIN pg_class c ON c.oid = i.indexrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public'
          AND c.relname = 'idx_jobs_source_id'
          AND i.indisvalid
          AND i.indrelid = 'public.jobs'::regclass
          AND pg_get_indexdef(i.indexrelid)
              = 'CREATE INDEX idx_jobs_source_id ON public.jobs USING btree (source_id)'
    ) THEN
        RAISE EXCEPTION 'idx_jobs_source_id is missing, invalid or not btree (source_id) on public.jobs';
    END IF;
END $$;
