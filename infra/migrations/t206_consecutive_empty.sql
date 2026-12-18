-- T2-06: consecutive_empty on sources for empty-listing streak (three empties = failure).
-- Additive column only. Run as postgres after backup when the owner approves apply.
-- The application must not execute this file.
-- Undo before anything depends on it: held/t206_consecutive_empty_rollback.sql.

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE public.sources
    ADD COLUMN IF NOT EXISTS consecutive_empty integer DEFAULT 0;

COMMENT ON COLUMN public.sources.consecutive_empty IS
    'Consecutive successful empty listings (found=0 warn/ok). Hard fails leave this unchanged (T2-06).';

COMMIT;
