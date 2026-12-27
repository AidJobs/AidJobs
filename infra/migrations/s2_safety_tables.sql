-- S-2: three empty tables for separating the crawl program from the website (tech-debt
-- close-out plan, lane S). scheduler_lease is read by orchestrator.start() from this PR on;
-- catalogue_signals (S-3) and crawl_requests (S-3 / S-4) have no reader or writer yet.
-- HELD: lives under infra/migrations/held/ and is listed under [held], so neither
-- migrate.py apply nor the Lightsail deploy runs it. Production apply needs its own
-- named owner approval (promote to [active] per held/README.md). No row writes.
-- Rollback: held/s2_safety_tables_rollback.sql (not listed in the manifest).
--
-- Additive only: three new tables, nothing else is altered. Keys are UUIDs, so no sequence
-- grants are needed (infra/roles/02_grants.sql). Each table grants itself here, as
-- 02_grants.sql will once it is promoted (decided 5 November 2026). No Row-Level Security:
-- the Supabase Data API it guarded is gone (Lightsail PostgreSQL since 13 December 2026).
-- The application must not execute this file.
--
-- Applying it (separate approval; held/README.md):
-- - Apply with the master database user (production's migrate URL), not aidjobs_migrate, which
--   lacks REFERENCES on sources and crawl_logs.
-- - Apply at a quiet time: adding the foreign keys briefly locks writes to sources and
--   crawl_logs (5 s lock timeout; on timeout nothing is created and a re-run is safe).
-- - Then restart the backend service and check that the crawl_scheduler row appears in
--   scheduler_lease and its renewed_at moves on about every 60 s: a running process looked for
--   the table once at startup and runs without a lease until restarted.
-- - The promote PR that applies it also adds the three tables to infra/roles/02_grants.sql
--   (and the test table lists and CI's table count). Re-running 02_grants.sql after the apply
--   but before that promote revokes the lease's grants and would stop crawling (the scheduler
--   waits for a lease it can no longer read).

BEGIN;

SET LOCAL lock_timeout = '5s';

-- One row per lease name. The crawl scheduler holds 'crawl_scheduler'; after the S-5 split
-- the crawl program (role crawler) holds it and the website (role web) never takes it.
-- Times are the database's clock (now()), so the hosts' clocks never matter.
CREATE TABLE IF NOT EXISTS public.scheduler_lease (
    name text PRIMARY KEY,
    holder_id text NOT NULL,
    holder_host text NOT NULL,
    holder_pid integer NOT NULL,
    holder_boot_id text NOT NULL DEFAULT '',
    holder_role text NOT NULL,
    acquired_at timestamp with time zone NOT NULL DEFAULT now(),
    renewed_at timestamp with time zone NOT NULL DEFAULT now(),
    expires_at timestamp with time zone NOT NULL,
    CONSTRAINT scheduler_lease_name_ck CHECK (name ~ '^[a-z][a-z0-9_]{0,62}$'),
    CONSTRAINT scheduler_lease_holder_id_ck CHECK (length(holder_id) BETWEEN 1 AND 400),
    CONSTRAINT scheduler_lease_holder_pid_ck CHECK (holder_pid > 0),
    CONSTRAINT scheduler_lease_holder_role_ck
        CHECK (holder_role = ANY (ARRAY['all'::text, 'crawler'::text])),
    -- Both from one statement's now(). acquired_at is kept across renewals, so it is not
    -- compared: after the database's clock steps back it may be later than renewed_at.
    CONSTRAINT scheduler_lease_times_ck CHECK (renewed_at < expires_at)
);

COMMENT ON TABLE public.scheduler_lease IS
    'S-2: which process may run a scheduler; one row per lease name, renewed by its holder.';
COMMENT ON COLUMN public.scheduler_lease.holder_id IS
    'host:pid:boot id of the holding process; only the holder renews or releases the row.';
COMMENT ON COLUMN public.scheduler_lease.holder_role IS
    'AIDJOBS_PROCESS_ROLE of the holder: all (one process) or crawler; web never holds it.';
COMMENT ON COLUMN public.scheduler_lease.expires_at IS
    'The lease lapses at this database time unless renewed; any process may then take it.';

-- Written by the crawl program when a crawl or the daily pass changed what the website's
-- caches show; read and marked consumed by the website, which then runs the catalogue pass,
-- drops the expired ids from the search index, sends search-engine notices and calls the
-- revalidate hook (S-3).
CREATE TABLE IF NOT EXISTS public.catalogue_signals (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamp with time zone NOT NULL DEFAULT now(),
    origin text NOT NULL,
    source_id uuid REFERENCES public.sources (id) ON DELETE SET NULL,
    run_id uuid REFERENCES public.crawl_logs (id) ON DELETE SET NULL,
    changed boolean NOT NULL,
    expired_ids uuid[] NOT NULL DEFAULT '{}'::uuid[],
    updated_ids uuid[] NOT NULL DEFAULT '{}'::uuid[],
    consumed_at timestamp with time zone,
    consumed_by text,
    CONSTRAINT catalogue_signals_origin_ck
        CHECK (origin = ANY (ARRAY['crawl'::text, 'enrich'::text, 'daily_pass'::text])),
    -- As crawl_changed_catalogue(): any expired or updated id means the catalogue changed.
    CONSTRAINT catalogue_signals_ids_mean_changed_ck
        CHECK (changed OR (cardinality(expired_ids) = 0 AND cardinality(updated_ids) = 0)),
    CONSTRAINT catalogue_signals_consumed_ck
        CHECK (consumed_by IS NULL OR consumed_at IS NOT NULL),
    CONSTRAINT catalogue_signals_consumed_by_ck
        CHECK (consumed_by IS NULL OR length(consumed_by) BETWEEN 1 AND 400)
);

CREATE INDEX IF NOT EXISTS idx_catalogue_signals_pending
    ON public.catalogue_signals (created_at, id)
    WHERE consumed_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_catalogue_signals_source_id
    ON public.catalogue_signals (source_id);
-- Deleting a source deletes its crawl_logs rows, which sets these run_ids to NULL.
CREATE INDEX IF NOT EXISTS idx_catalogue_signals_run_id
    ON public.catalogue_signals (run_id) WHERE run_id IS NOT NULL;

COMMENT ON TABLE public.catalogue_signals IS
    'S-2/S-3: catalogue changes the crawl program hands to the website; consumed once.';
COMMENT ON COLUMN public.catalogue_signals.source_id IS
    'Source of the crawl; set to NULL if the source is deleted (the expired ids still count).';
COMMENT ON COLUMN public.catalogue_signals.changed IS
    'False when the crawl only re-observed jobs (served at most hourly, as today).';
COMMENT ON COLUMN public.catalogue_signals.expired_ids IS
    'Jobs that closed: dropped from the search index and sent as URL_DELETED.';
COMMENT ON COLUMN public.catalogue_signals.updated_ids IS
    'Jobs created, updated, returned or unsuppressed: sent as URL_UPDATED.';

-- An admin "crawl now" request, queued by the website and served by the crawl program
-- (S-3 / S-4). ON DELETE CASCADE: a request cannot be served once its source is gone, and
-- the run it started is kept in crawl_logs (which the source delete also cascades).
CREATE TABLE IF NOT EXISTS public.crawl_requests (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id uuid NOT NULL REFERENCES public.sources (id) ON DELETE CASCADE,
    kind text NOT NULL DEFAULT 'crawl',
    requested_at timestamp with time zone NOT NULL DEFAULT now(),
    requested_by text,
    status text NOT NULL DEFAULT 'queued',
    picked_at timestamp with time zone,
    picked_by text,
    finished_at timestamp with time zone,
    run_id uuid REFERENCES public.crawl_logs (id) ON DELETE SET NULL,
    result text,
    CONSTRAINT crawl_requests_kind_ck
        CHECK (kind = ANY (ARRAY['crawl'::text, 'enrich'::text])),
    CONSTRAINT crawl_requests_status_ck
        CHECK (status = ANY (ARRAY['queued'::text, 'running'::text, 'done'::text,
                                   'failed'::text, 'cancelled'::text])),
    CONSTRAINT crawl_requests_status_times_ck CHECK (
        (status = 'queued' AND picked_at IS NULL AND finished_at IS NULL)
        OR (status = 'running' AND picked_at IS NOT NULL AND finished_at IS NULL)
        OR (status IN ('done', 'failed') AND picked_at IS NOT NULL AND finished_at IS NOT NULL)
        OR (status = 'cancelled' AND finished_at IS NOT NULL)
    ),
    CONSTRAINT crawl_requests_requested_by_ck
        CHECK (requested_by IS NULL OR length(requested_by) BETWEEN 1 AND 200),
    CONSTRAINT crawl_requests_picked_by_ck
        CHECK (picked_by IS NULL OR length(picked_by) BETWEEN 1 AND 400),
    CONSTRAINT crawl_requests_result_ck
        CHECK (result IS NULL OR length(result) <= 2000)
);

-- A second click while a request for the same source and kind is open adds nothing.
CREATE UNIQUE INDEX IF NOT EXISTS uq_crawl_requests_open
    ON public.crawl_requests (source_id, kind)
    WHERE status = ANY (ARRAY['queued'::text, 'running'::text]);
CREATE INDEX IF NOT EXISTS idx_crawl_requests_queued
    ON public.crawl_requests (requested_at, id)
    WHERE status = 'queued';
CREATE INDEX IF NOT EXISTS idx_crawl_requests_source_id
    ON public.crawl_requests (source_id, requested_at DESC);
CREATE INDEX IF NOT EXISTS idx_crawl_requests_run_id
    ON public.crawl_requests (run_id) WHERE run_id IS NOT NULL;

COMMENT ON TABLE public.crawl_requests IS
    'S-2/S-3/S-4: admin crawl-now requests the crawl program serves in order.';
COMMENT ON COLUMN public.crawl_requests.picked_by IS
    'holder_id of the crawl program that took the request.';
COMMENT ON COLUMN public.crawl_requests.result IS
    'Short stored message (as crawl_logs.message), never raw error text.';

-- IF NOT EXISTS skips a same-named table of another shape (column names or types); refuse that.
DO $$
DECLARE
    expected constant jsonb := '{
        "scheduler_lease": [
            "acquired_at timestamp with time zone", "expires_at timestamp with time zone",
            "holder_boot_id text", "holder_host text", "holder_id text", "holder_pid integer",
            "holder_role text", "name text", "renewed_at timestamp with time zone"],
        "catalogue_signals": [
            "changed boolean", "consumed_at timestamp with time zone", "consumed_by text",
            "created_at timestamp with time zone", "expired_ids uuid[]", "id uuid",
            "origin text", "run_id uuid", "source_id uuid", "updated_ids uuid[]"],
        "crawl_requests": [
            "finished_at timestamp with time zone", "id uuid", "kind text",
            "picked_at timestamp with time zone", "picked_by text",
            "requested_at timestamp with time zone", "requested_by text", "result text",
            "run_id uuid", "source_id uuid", "status text"]
    }';
    tbl text;
    found jsonb;
BEGIN
    FOR tbl IN SELECT jsonb_object_keys(expected) LOOP
        SELECT coalesce(jsonb_agg(a.attname::text || ' ' || format_type(a.atttypid, a.atttypmod)
                                  ORDER BY a.attname::text COLLATE "C"), '[]'::jsonb)
          INTO found
          FROM pg_attribute a
         WHERE a.attrelid = format('public.%I', tbl)::regclass
           AND a.attnum > 0 AND NOT a.attisdropped;
        IF found IS DISTINCT FROM expected -> tbl THEN
            RAISE EXCEPTION 'public.% exists with other columns: %', tbl, found;
        END IF;
    END LOOP;
END $$;

GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.scheduler_lease TO aidjobs_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.catalogue_signals TO aidjobs_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.crawl_requests TO aidjobs_app;
GRANT SELECT ON TABLE public.scheduler_lease TO aidjobs_readonly;
GRANT SELECT ON TABLE public.catalogue_signals TO aidjobs_readonly;
GRANT SELECT ON TABLE public.crawl_requests TO aidjobs_readonly;

COMMIT;
