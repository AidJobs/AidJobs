-- Rollback for w69_d7_first_seen.sql. Only before anything depends on the columns.

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE public.jobs
    DROP COLUMN IF EXISTS working_end_at,
    DROP COLUMN IF EXISTS first_seen_at;

COMMIT;
