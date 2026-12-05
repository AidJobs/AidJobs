-- UNICEF blank-description enrich: mark crawl_logs rows that are not listing crawls
-- so health and "latest listing" queries can skip them (plan review must-fix).
-- Run as postgres in Supabase's SQL editor after a manual backup, then before or with
-- the merge of the code that writes run_kind. The application must not execute this file.
--
-- Additive only: nullable column, no default, no backfill. Null means a normal listing crawl.
-- Undo, only before anything depends on it: unicef_blank_desc_enrich_run_kind_rollback.sql.

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE public.crawl_logs
    ADD COLUMN IF NOT EXISTS run_kind TEXT;

COMMENT ON COLUMN public.crawl_logs.run_kind IS
    'Null = listing crawl. blank_desc_enrich = capped job-page description fill (no listing).';

COMMIT;
