-- W-69 / T2-02 / D-7: first_seen_at and working_end_at for no-deadline shelf-life.
-- Run as postgres after a backup, when the owner explicitly approves applying this
-- migration (chat 1 owns the runner; T1-04 / T1-05 or an explicit apply approval).
-- The application must not execute this file.
--
-- Additive: new nullable columns; backfill first_seen_at from created_at; set
-- working_end_at only for rows with no deadline (first_seen::date + 60 days).
-- Undo before anything depends on them: w69_d7_first_seen_rollback.sql.

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE public.jobs
    ADD COLUMN IF NOT EXISTS first_seen_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS working_end_at DATE;

COMMENT ON COLUMN public.jobs.first_seen_at IS
    'When AidJobs first stored this job (W-69 / D-7). Set once on insert; never moved.';
COMMENT ON COLUMN public.jobs.working_end_at IS
    'Working end date for jobs with no employer deadline (first seen + 60 days, '
    'extended on a successful re-check). Null when a stored deadline exists (W-69 / D-7).';

UPDATE public.jobs
SET first_seen_at = created_at
WHERE first_seen_at IS NULL
  AND created_at IS NOT NULL;

UPDATE public.jobs
SET working_end_at = (COALESCE(first_seen_at, created_at)::date + 60)
WHERE working_end_at IS NULL
  AND deadline IS NULL
  AND COALESCE(first_seen_at, created_at) IS NOT NULL;

COMMIT;
