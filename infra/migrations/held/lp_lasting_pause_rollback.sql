-- Undo infra/migrations/lp_lasting_pause.sql. Only before anything depends
-- on lasting_pause. Run as postgres.

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE public.sources
    DROP COLUMN IF EXISTS lasting_pause;

COMMIT;
