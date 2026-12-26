-- C-3: the search-text trigger fires on INSERT and on UPDATE OF the four columns its function
-- reads (title, org_name, description_snippet, mission_tags), instead of on every UPDATE of
-- jobs. A crawl's sighting (last_seen_at) and other writes that leave those columns alone no
-- longer recompute search_tsv; it would have computed the same value from the same inputs.
-- HELD: lives under infra/migrations/held/ and is listed under [held], so neither
-- migrate.py apply nor the Lightsail deploy runs it. Production apply needs its own
-- named owner approval (promote to [active] per held/README.md). No row writes. Safe to re-run.
-- Rollback: held/c3_jobs_tsv_trigger_columns_rollback.sql (not listed in the manifest).
--
-- CREATE OR REPLACE TRIGGER (PostgreSQL 14 and later) swaps the definition in place under
-- SHARE ROW EXCLUSIVE: reads of jobs carry on, writes wait at most lock_timeout, and there is
-- no moment without the trigger. The application must not execute this file.
-- Before applying, follow the C-3 checks in held/README.md: after this change a stale or NULL
-- search_tsv is no longer refreshed by the next crawl's UPDATE, so any such row is a stop.

BEGIN;

SET LOCAL lock_timeout = '5s';

-- The function must still be exactly the one these four columns were read from (the
-- baseline's, whitespace aside). If it reads anything else, refuse and change nothing.
-- The comparison drops all whitespace, so it cannot tell array_to_string(..., ' ') from
-- array_to_string(..., ''); it still proves which columns the function reads, which is what
-- the narrowing depends on.
DO $$
BEGIN
    IF (
        SELECT regexp_replace(prosrc, '\s+', '', 'g')
        FROM pg_proc
        WHERE oid = 'public.jobs_tsv_update()'::regprocedure
    ) IS DISTINCT FROM 'BEGINNEW.search_tsv:=setweight(to_tsvector(''english'',COALESCE(NEW.title,'''')),''A'')||setweight(to_tsvector(''english'',COALESCE(NEW.org_name,'''')),''B'')||setweight(to_tsvector(''english'',COALESCE(NEW.description_snippet,'''')),''C'')||setweight(to_tsvector(''english'',COALESCE(array_to_string(NEW.mission_tags,''''),'''')),''D'');RETURNNEW;END;' THEN
        RAISE EXCEPTION 'jobs_tsv_update() is not the function C-3 was written for; not changing its trigger';
    END IF;
END $$;

CREATE OR REPLACE TRIGGER jobs_tsv_trigger
    BEFORE INSERT OR UPDATE OF title, org_name, description_snippet, mission_tags ON public.jobs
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
          AND (
              SELECT array_agg(a.attname::text ORDER BY a.attname::text)
              FROM pg_attribute a
              WHERE a.attrelid = t.tgrelid AND a.attnum = ANY (t.tgattr::int2[])
          ) = ARRAY['description_snippet', 'mission_tags', 'org_name', 'title']
    ) THEN
        RAISE EXCEPTION 'jobs_tsv_trigger is not BEFORE INSERT OR UPDATE OF the four search columns';
    END IF;
END $$;

COMMIT;
