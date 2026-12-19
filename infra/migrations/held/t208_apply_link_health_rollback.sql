-- Undo t208_apply_link_health.sql. Not listed in the manifest. No data copy.
-- Only before persist/admin writers depend on the columns.

BEGIN;

SET LOCAL lock_timeout = '5s';

DROP INDEX IF EXISTS public.idx_jobs_link_status;

ALTER TABLE public.jobs DROP CONSTRAINT IF EXISTS jobs_link_status_ck;

ALTER TABLE public.jobs
    DROP COLUMN IF EXISTS last_checked_at,
    DROP COLUMN IF EXISTS link_status;

COMMIT;
