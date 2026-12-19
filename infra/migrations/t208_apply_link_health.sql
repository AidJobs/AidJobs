-- T2-08 PR1: last_checked_at and link_status on jobs (Apply-link Layer B health).
-- Empty columns only (no row writes / probe backfill). Rollback stays
-- held/t208_apply_link_health_rollback.sql (not listed in the manifest).
-- Persist + admin review is a later PR. The application must not execute this file.

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE public.jobs
    ADD COLUMN IF NOT EXISTS last_checked_at timestamptz;

ALTER TABLE public.jobs
    ADD COLUMN IF NOT EXISTS link_status text;

COMMENT ON COLUMN public.jobs.last_checked_at IS
    'When Layer B last classified this job''s Apply URL (T2-08). UTC. Null = never probed or cleared after apply_url change. Not crawl last_seen_at; not link_validations.validated_at.';

COMMENT ON COLUMN public.jobs.link_status IS
    'Last Apply-link Layer B probe label (T2-08): ok, hard_404, soft_404, or inconclusive. Null when never probed. Not a crawl field; not link_validations.is_valid.';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'jobs_link_status_ck'
    ) THEN
        ALTER TABLE public.jobs
            ADD CONSTRAINT jobs_link_status_ck CHECK (
                link_status IS NULL
                OR link_status IN ('ok', 'hard_404', 'soft_404', 'inconclusive')
            );
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_jobs_link_status
    ON public.jobs (link_status)
    WHERE link_status IN ('hard_404', 'soft_404');

COMMIT;
