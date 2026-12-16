# Schema baseline and drift (T1-04 / W-67)

Committed authority for the production `public` schema shape: `infra/schema_baseline.sql`.

## What it is

- Schema-only dump of live Lightsail PostgreSQL `public` tables (no row data).
- Produced with `scripts/dump-schema-baseline.ps1` (hybrid dump on the host: `pg_dump` for tables `aidjobs_app` can SELECT, catalog DDL for the rest; then `scripts/_postprocess_schema_baseline.py` strips RDS/`restrict` noise and Supabase-era RLS policies so vanilla PostgreSQL 17 / CI can load it).
- Already-applied files under `infra/migrations/` are absorbed into the baseline (listed in the file header). Do not re-run them on a database built from it.
- Unapplied Gate 8 organisation migrations stay for T1-05. `infra/schema.sql` and `apps/backend/tests/sql/crawl_schema.sql` are retired stubs.

## Refresh the baseline

1. Ask the owner once (read-only; no production DDL).
2. From the repo root: `& .\scripts\dump-schema-baseline.ps1`
3. Commit the updated `infra/schema_baseline.sql` with any CI/test fixes on a branch.

## Weekly drift check

1. Ask before the SSH session if none is already approved for the week.
2. `& .\scripts\check-schema-drift.ps1`
3. Exit 0 = live tables/columns/check **names** match the committed baseline. Exit 1 = unexplained drift; do **not** auto-apply — investigate, then either refresh the baseline (intentional change) or fix production (unintentional).

### What the drift script does and does not compare

**Compares:** public table names; column names + nullability for tables present on both sides; check-constraint **names**.

**Does not compare (known blind spots):** column type text formatting, defaults, indexes, foreign keys, triggers, function bodies, privileges, RLS policies (stripped from the baseline for CI). A type-only or index-only production change can report `drift=ok`. After any intentional DDL, refresh the baseline with `dump-schema-baseline.ps1` rather than relying on the weekly check alone.

## CI

Backend CI ownership / lifecycle DB tests load `infra/schema_baseline.sql` into the PostgreSQL 17.6 service database (roles still from `infra/roles/`). Migrations: see `docs/runbooks/schema-migrations.md` (T1-05).
