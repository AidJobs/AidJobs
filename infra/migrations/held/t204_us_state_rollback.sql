-- Undo t204_us_state.sql. Not listed in the manifest. No data copy.

BEGIN;

SET LOCAL lock_timeout = '5s';

DROP INDEX IF EXISTS public.idx_jobs_us_state;

ALTER TABLE public.jobs DROP CONSTRAINT IF EXISTS jobs_us_state_basis_ck;

ALTER TABLE public.jobs
    DROP COLUMN IF EXISTS us_state_basis,
    DROP COLUMN IF EXISTS us_state;

COMMIT;
