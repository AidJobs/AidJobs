-- Retired as the schema authority (T1-04 / W-67).
-- Use infra/schema_baseline.sql (read-only production public-schema dump) instead.
-- Already-applied infra/migrations/*.sql are absorbed into that baseline; do not re-run
-- them on a fresh database built from it. Unapplied Gate 8 files stay under infra/migrations/
-- for T1-05. This stub remains so old paths fail loudly instead of applying a Supabase-era shape.
DO $$ BEGIN
  RAISE EXCEPTION 'infra/schema.sql retired: use infra/schema_baseline.sql (T1-04 / W-67)';
END $$;
