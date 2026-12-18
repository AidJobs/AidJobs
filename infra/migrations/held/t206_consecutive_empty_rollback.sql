-- Undo infra/migrations/t206_consecutive_empty.sql. Only before anything depends
-- on consecutive_empty. Run as postgres.

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE public.sources
    DROP COLUMN IF EXISTS consecutive_empty;

COMMIT;
