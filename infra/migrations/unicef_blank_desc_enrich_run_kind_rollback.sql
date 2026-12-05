-- Undo unicef_blank_desc_enrich_run_kind.sql. Run as postgres. Stops if a crawl holds crawl_logs.

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE public.crawl_logs
    DROP COLUMN IF EXISTS run_kind;

COMMIT;
