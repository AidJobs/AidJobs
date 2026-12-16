-- Retired as the schema authority (T1-04 / W-67).
-- Use infra/schema_baseline.sql (read-only production public-schema dump) instead.
-- Already-applied infra/migrations/*.sql are absorbed into that baseline; do not re-run
-- them on a fresh database built from it. Gate 8 and W-69 live under infra/migrations/held/
-- until explicit apply approval (T1-05 runner). This stub remains so old paths fail loudly.
DO $$ BEGIN
  RAISE EXCEPTION 'infra/schema.sql retired: use infra/schema_baseline.sql (T1-04 / W-67)';
END $$;
