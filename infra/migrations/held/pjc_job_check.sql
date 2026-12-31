-- Per-job confirmation rule (contract section 6, amendment of 31 December 2026):
-- jobs.last_confirmed_at and the daily log table job_check_days.
-- Plan: docs/architecture/per-job-check-trial-2026-12-30.md section 8.1.
-- Runbook: docs/runbooks/per-job-check.md. Pre-apply checks: held/README.md.
-- Production apply needs its own named owner approval. No row writes, no backfill.
-- Rollback: held/pjc_job_check_rollback.sql (not listed in the manifest).
-- The application must not execute this file.
--
-- Additive only. The table's key is a date, so no sequence grants are needed. The table
-- grants itself here, as infra/roles/02_grants.sql does once this file is promoted.
-- Applying it starts the report-only week at the next daily run (contracts/job_check_mode.py).

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE public.jobs
    ADD COLUMN IF NOT EXISTS last_confirmed_at timestamp with time zone;

COMMENT ON COLUMN public.jobs.last_confirmed_at IS
    'When a per-job check last confirmed this job open (contract section 6). Null = never, or cleared after apply_url changed. last_seen_at stays the crawl''s sighting.';

CREATE TABLE IF NOT EXISTS public.job_check_days (
    day date PRIMARY KEY,
    mode text NOT NULL,
    state text NOT NULL DEFAULT 'running',
    started_at timestamp with time zone NOT NULL DEFAULT now(),
    finished_at timestamp with time zone,
    checks_used integer NOT NULL DEFAULT 0,
    counts jsonb NOT NULL DEFAULT '{}'::jsonb,
    per_source jsonb NOT NULL DEFAULT '{}'::jsonb,
    hosts jsonb NOT NULL DEFAULT '{}'::jsonb,
    pending jsonb NOT NULL DEFAULT '[]'::jsonb,
    applied jsonb NOT NULL DEFAULT '[]'::jsonb,
    simulation jsonb NOT NULL DEFAULT '{}'::jsonb,
    CONSTRAINT job_check_days_mode_ck CHECK (mode = ANY (ARRAY['report'::text, 'live'::text])),
    CONSTRAINT job_check_days_state_ck
        CHECK (state = ANY (ARRAY['running'::text, 'applied'::text, 'braked'::text,
                                  'skipped'::text])),
    CONSTRAINT job_check_days_checks_ck CHECK (checks_used >= 0)
);

COMMENT ON TABLE public.job_check_days IS
    'Per-job confirmation rule: one row per UTC day of the daily run; counts, ids and verdicts only. Kept 90 days.';
COMMENT ON COLUMN public.job_check_days.counts IS
    'Day totals, limits, alerts and skip reason.';
COMMENT ON COLUMN public.job_check_days.per_source IS
    'Totals per source id.';
COMMENT ON COLUMN public.job_check_days.hosts IS
    'Refusals, refusal streaks, held-back job ids and lock times per host.';
COMMENT ON COLUMN public.job_check_days.pending IS
    'Verdicts recorded by the run: job id, verdict, URL and time.';
COMMENT ON COLUMN public.job_check_days.applied IS
    'Changes written in live mode: job id, action, prior state and resulting state.';
COMMENT ON COLUMN public.job_check_days.simulation IS
    'Report-only state per job id, validation results and projected removals.';

-- IF NOT EXISTS skips a same-named table of another shape; refuse that.
DO $$
DECLARE
    expected constant jsonb := '[
        "applied jsonb", "checks_used integer", "counts jsonb", "day date",
        "finished_at timestamp with time zone", "hosts jsonb", "mode text", "pending jsonb",
        "per_source jsonb", "simulation jsonb", "started_at timestamp with time zone",
        "state text"]';
    found jsonb;
BEGIN
    SELECT coalesce(jsonb_agg(a.attname::text || ' ' || format_type(a.atttypid, a.atttypmod)
                              ORDER BY a.attname::text COLLATE "C"), '[]'::jsonb)
      INTO found
      FROM pg_attribute a
     WHERE a.attrelid = 'public.job_check_days'::regclass
       AND a.attnum > 0 AND NOT a.attisdropped;
    IF found IS DISTINCT FROM expected THEN
        RAISE EXCEPTION 'public.job_check_days exists with other columns: %', found;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute
         WHERE attrelid = 'public.jobs'::regclass AND attname = 'last_confirmed_at'
           AND NOT attisdropped AND atttypid = 'timestamptz'::regtype AND NOT attnotnull
    ) THEN
        RAISE EXCEPTION 'public.jobs.last_confirmed_at exists with another shape';
    END IF;
END $$;

GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.job_check_days TO aidjobs_app;
GRANT SELECT ON TABLE public.job_check_days TO aidjobs_readonly;

COMMIT;
