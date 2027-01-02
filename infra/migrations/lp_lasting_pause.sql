-- Lasting pause: sources.lasting_pause marks an administrator pause that the weekly
-- retry must not undo. Auto-pause stays status = paused with lasting_pause false.
-- Additive column only. Existing rows stay false. No backfill sets the flag true.
-- Run as postgres after backup when the owner approves apply.
-- The application must not execute this file.
-- Undo before anything depends on it: held/lp_lasting_pause_rollback.sql.

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE public.sources
    ADD COLUMN IF NOT EXISTS lasting_pause boolean NOT NULL DEFAULT false;

COMMENT ON COLUMN public.sources.lasting_pause IS
    'True when an administrator lasting-paused this source. Auto-pause leaves this false so the weekly retry still runs.';

COMMIT;
