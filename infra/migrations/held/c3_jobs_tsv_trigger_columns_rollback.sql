-- Undo c3_jobs_tsv_trigger_columns.sql: the search-text trigger fires on every INSERT and
-- UPDATE of jobs again, exactly as in infra/schema_baseline.sql. Not listed in the manifest.
-- No row writes. Safe to re-run. In place under SHARE ROW EXCLUSIVE, as the forward file.

BEGIN;

SET LOCAL lock_timeout = '5s';

CREATE OR REPLACE TRIGGER jobs_tsv_trigger
    BEFORE INSERT OR UPDATE ON public.jobs
    FOR EACH ROW EXECUTE FUNCTION public.jobs_tsv_update();

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_trigger t
        WHERE t.tgrelid = 'public.jobs'::regclass
          AND t.tgname = 'jobs_tsv_trigger'
          AND NOT t.tgisinternal
          AND t.tgenabled = 'O'
          AND t.tgfoid = 'public.jobs_tsv_update()'::regprocedure
          AND t.tgtype = 23  -- FOR EACH ROW (1) + BEFORE (2) + INSERT (4) + UPDATE (16)
          AND t.tgqual IS NULL
          AND cardinality(t.tgattr::int2[]) = 0
    ) THEN
        RAISE EXCEPTION 'jobs_tsv_trigger is not BEFORE INSERT OR UPDATE on every column';
    END IF;
END $$;

COMMIT;
