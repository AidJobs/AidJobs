-- Undo infra/migrations/s2_safety_tables.sql (S-2). Never listed in the manifest. Run as the role that
-- applied it (the migrate URL). Drops the three tables, their rows and their grants.
-- While the application runs, the scheduler lease guard notices the table is gone at its
-- next renewal and runs the scheduler without a lease, as before S-2. Only drop
-- catalogue_signals and crawl_requests before S-3 / S-4 depend on them.

BEGIN;

SET LOCAL lock_timeout = '5s';

DROP TABLE IF EXISTS public.crawl_requests;
DROP TABLE IF EXISTS public.catalogue_signals;
DROP TABLE IF EXISTS public.scheduler_lease;

COMMIT;
