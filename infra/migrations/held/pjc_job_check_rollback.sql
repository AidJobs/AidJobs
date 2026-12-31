-- Undo infra/migrations/pjc_job_check.sql (per-job confirmation rule). Never listed in the
-- manifest. Run as the role that applied it (the migrate URL). Drops job_check_days with its
-- rows and grants, and jobs.last_confirmed_at. Needs its own approval. Only after the rule is
-- on hold or off and both units have restarted: live and hold need this column and table.

BEGIN;

SET LOCAL lock_timeout = '5s';

DROP TABLE IF EXISTS public.job_check_days;

ALTER TABLE public.jobs
    DROP COLUMN IF EXISTS last_confirmed_at;

COMMIT;
