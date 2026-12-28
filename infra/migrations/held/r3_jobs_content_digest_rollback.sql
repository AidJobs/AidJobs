-- Undo r3_jobs_content_digest.sql. Not listed in the manifest. No data copy: the digest is
-- derived from the row. Safe to re-run. A running backend's next catalogue pass finds no
-- trigger and runs the full pass, as before R-3.

BEGIN;

SET LOCAL lock_timeout = '5s';

DROP TRIGGER IF EXISTS r3_jobs_content_digest_trigger ON public.jobs;
DROP FUNCTION IF EXISTS public.jobs_content_digest_update();
ALTER TABLE public.jobs DROP COLUMN IF EXISTS content_digest;

COMMIT;
