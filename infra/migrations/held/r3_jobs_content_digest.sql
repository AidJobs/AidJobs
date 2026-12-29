-- R-3: jobs.content_digest, kept by a trigger on every INSERT of a job and every UPDATE that
-- names a covered column or content_digest. The crawler's save writes it in the same statement
-- as the job; so does every other writer (admin edits, expiry, backfills). A sighting's
-- last_seen_at update does not fire it. The catalogue pass reads this digest to find the
-- changed jobs instead of hashing every description.
-- HELD: lives under infra/migrations/held/ and is listed under [held], so neither
-- migrate.py apply nor the Lightsail deploy runs it. Production apply needs its own
-- named owner approval (promote to [active] per held/README.md). No row writes: existing rows
-- stay NULL and the pass computes their digest while reading. Safe to re-run.
-- Rollback: held/r3_jobs_content_digest_rollback.sql (not listed in the manifest).
--
-- ADD COLUMN without a default only changes the catalogue, under a brief ACCESS EXCLUSIVE lock
-- (at most lock_timeout). The application must not execute this file. Needs us_state (T2-04)
-- and organisation_id (Gate 8), both [active].

BEGIN;

SET LOCAL lock_timeout = '5s';

DO $$
DECLARE
    missing text;
BEGIN
    SELECT string_agg(c, ', ') INTO missing
      FROM unnest(ARRAY['title', 'org_name', 'location_raw', 'country_iso', 'us_state', 'is_remote', 'deadline', 'apply_url', 'source_id', 'organisation_id', 'description', 'contract_type', 'advert_language', 'status', 'deleted_at']) AS c
     WHERE NOT EXISTS (
         SELECT 1 FROM pg_attribute a
          WHERE a.attrelid = 'public.jobs'::regclass AND a.attname = c AND NOT a.attisdropped);
    IF coalesce(missing, '') <> '' THEN
        RAISE EXCEPTION 'public.jobs lacks columns R-3 reads: %', missing;
    END IF;
END $$;

ALTER TABLE public.jobs ADD COLUMN IF NOT EXISTS content_digest text;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute a
         WHERE a.attrelid = 'public.jobs'::regclass AND a.attname = 'content_digest'
           AND NOT a.attisdropped AND a.atttypid = 'text'::regtype
           AND NOT a.attnotnull AND NOT a.atthasdef
    ) THEN
        RAISE EXCEPTION 'public.jobs.content_digest exists with another shape';
    END IF;
END $$;

COMMENT ON COLUMN public.jobs.content_digest IS
    'R-3: MD5 of the columns the catalogue reads, kept by r3_jobs_content_digest_trigger. Null until the row is next changed or backfilled.';

CREATE OR REPLACE FUNCTION public.jobs_content_digest_update() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path = pg_catalog, pg_temp
AS $r3$
BEGIN
    IF TG_OP = 'UPDATE'
            AND OLD.title IS NOT DISTINCT FROM NEW.title
            AND OLD.org_name IS NOT DISTINCT FROM NEW.org_name
            AND OLD.location_raw IS NOT DISTINCT FROM NEW.location_raw
            AND OLD.country_iso IS NOT DISTINCT FROM NEW.country_iso
            AND OLD.us_state IS NOT DISTINCT FROM NEW.us_state
            AND OLD.is_remote IS NOT DISTINCT FROM NEW.is_remote
            AND OLD.deadline IS NOT DISTINCT FROM NEW.deadline
            AND OLD.apply_url IS NOT DISTINCT FROM NEW.apply_url
            AND OLD.source_id IS NOT DISTINCT FROM NEW.source_id
            AND OLD.organisation_id IS NOT DISTINCT FROM NEW.organisation_id
            AND OLD.description IS NOT DISTINCT FROM NEW.description
            AND OLD.contract_type IS NOT DISTINCT FROM NEW.contract_type
            AND OLD.advert_language IS NOT DISTINCT FROM NEW.advert_language
            AND OLD.status IS NOT DISTINCT FROM NEW.status
            AND OLD.deleted_at IS NOT DISTINCT FROM NEW.deleted_at
            AND NEW.content_digest IS NOT DISTINCT FROM OLD.content_digest THEN
        RETURN NEW;
    END IF;
    NEW.content_digest := md5(
        coalesce(octet_length(NEW.title)::text || ':' || NEW.title, '-')
        || coalesce(octet_length(NEW.org_name)::text || ':' || NEW.org_name, '-')
        || coalesce(octet_length(NEW.location_raw)::text || ':' || NEW.location_raw, '-')
        || coalesce(octet_length(NEW.country_iso)::text || ':' || NEW.country_iso, '-')
        || coalesce(octet_length(NEW.us_state)::text || ':' || NEW.us_state, '-')
        || coalesce(octet_length(NEW.is_remote::text)::text || ':' || NEW.is_remote::text, '-')
        || coalesce(octet_length((CASE WHEN isfinite(NEW.deadline) THEN (NEW.deadline - DATE '2000-01-01')::text ELSE NEW.deadline::text END))::text || ':' || (CASE WHEN isfinite(NEW.deadline) THEN (NEW.deadline - DATE '2000-01-01')::text ELSE NEW.deadline::text END), '-')
        || coalesce(octet_length(NEW.apply_url)::text || ':' || NEW.apply_url, '-')
        || coalesce(octet_length(NEW.source_id::text)::text || ':' || NEW.source_id::text, '-')
        || coalesce(octet_length(NEW.organisation_id::text)::text || ':' || NEW.organisation_id::text, '-')
        || coalesce(octet_length(NEW.description)::text || ':' || NEW.description, '-')
        || coalesce(octet_length(NEW.contract_type)::text || ':' || NEW.contract_type, '-')
        || coalesce(octet_length(NEW.advert_language)::text || ':' || NEW.advert_language, '-')
        || coalesce(octet_length(NEW.status)::text || ':' || NEW.status, '-')
        || coalesce(octet_length((NEW.deleted_at IS NULL)::text)::text || ':' || (NEW.deleted_at IS NULL)::text, '-')
    );
    RETURN NEW;
END;
$r3$;

-- Named to fire after jobs_tsv_trigger (BEFORE triggers fire in name order).
CREATE OR REPLACE TRIGGER r3_jobs_content_digest_trigger
    BEFORE INSERT OR UPDATE OF title, org_name, location_raw, country_iso, us_state, is_remote, deadline, apply_url, source_id, organisation_id, description, contract_type, advert_language, status, deleted_at, content_digest
    ON public.jobs
    FOR EACH ROW EXECUTE FUNCTION public.jobs_content_digest_update();

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_trigger t
        WHERE t.tgrelid = 'public.jobs'::regclass
          AND t.tgname = 'r3_jobs_content_digest_trigger'
          AND NOT t.tgisinternal
          AND t.tgenabled = 'O'
          AND t.tgfoid = 'public.jobs_content_digest_update()'::regprocedure
          AND t.tgtype = 23  -- FOR EACH ROW (1) + BEFORE (2) + INSERT (4) + UPDATE (16)
          AND t.tgqual IS NULL
          AND ARRAY(SELECT a.attname::text COLLATE "C" FROM pg_attribute a
                     WHERE a.attrelid = t.tgrelid AND a.attnum = ANY(t.tgattr::int2[])
                     ORDER BY 1)
              = ARRAY(SELECT c COLLATE "C" FROM unnest(ARRAY['title', 'org_name', 'location_raw', 'country_iso', 'us_state', 'is_remote', 'deadline', 'apply_url', 'source_id', 'organisation_id', 'description', 'contract_type', 'advert_language', 'status', 'deleted_at', 'content_digest']) AS c ORDER BY 1)
    ) THEN
        RAISE EXCEPTION 'r3_jobs_content_digest_trigger is not BEFORE INSERT OR UPDATE OF the covered columns';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_trigger t
        WHERE t.tgrelid = 'public.jobs'::regclass AND NOT t.tgisinternal
          AND (t.tgtype::int & 3) = 3
          AND t.tgname <> 'r3_jobs_content_digest_trigger'
          AND (t.tgname <> 'jobs_tsv_trigger'
               OR t.tgfoid IS DISTINCT FROM to_regprocedure('public.jobs_tsv_update()')::oid)
    ) THEN
        RAISE EXCEPTION 'public.jobs has another BEFORE row trigger besides jobs_tsv_trigger';
    END IF;
END $$;

COMMIT;
