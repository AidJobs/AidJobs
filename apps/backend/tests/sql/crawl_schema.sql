-- Retired as a separate 4-table snapshot (T1-04 / W-67).
-- Load infra/schema_baseline.sql instead (production public schema, CI ownership tests).
-- This file is kept only so old paths fail with a clear message when sourced by mistake.
DO $$ BEGIN
  RAISE EXCEPTION 'crawl_schema.sql retired: use infra/schema_baseline.sql (T1-04 / W-67)';
END $$;
