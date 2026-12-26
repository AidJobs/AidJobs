-- Undo c1_jobs_source_id_index.sql. Not listed in the manifest. No data change.
-- psql only, and no BEGIN/COMMIT: DROP INDEX CONCURRENTLY cannot run inside a
-- transaction block; CONCURRENTLY never blocks crawler reads or writes on jobs.

SET lock_timeout = '30s';

DROP INDEX CONCURRENTLY IF EXISTS public.idx_jobs_source_id;
