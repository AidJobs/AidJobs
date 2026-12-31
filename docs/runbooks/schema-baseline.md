# Schema baseline and drift (T1-04 / W-67)

Committed authority for the production `public` schema shape: `infra/schema_baseline.sql`.

## What it is

- Schema-only dump of live Lightsail PostgreSQL `public` tables (no row data).
- Produced with `scripts/dump-schema-baseline.ps1` (hybrid dump on the host: `pg_dump` for tables `aidjobs_app` can SELECT, catalog DDL for the rest; then `scripts/_postprocess_schema_baseline.py` strips RDS/`restrict` noise and Supabase-era RLS policies so vanilla PostgreSQL 17 / CI can load it).
- The 15 files under `[absorbed]` in `infra/migrations/manifest.txt` are folded into the baseline (listed in the file header). Do not re-run them on a database built from it.
- The 10 files under `[active]` are applied on production but are **not** in the committed dump (last refreshed by #550, 17 December 2026). Production's shape is the baseline plus those files. The earlier five are T2-04, the two Gate 8 files, T2-06 and T2-08. The four close-out migrations and the per-job check:

| File | Promoted | Not in the dump |
|---|---|---|
| `c1_jobs_source_id_index.sql` | #626, 27 Dec 2026 | Index `idx_jobs_source_id` |
| `s2_safety_tables.sql` | #633, 28 Dec 2026 IST | Tables `scheduler_lease`, `catalogue_signals`, `crawl_requests` |
| `c3_jobs_tsv_trigger_columns.sql` | #634, 28 Dec 2026 IST | Narrowed `jobs_tsv_trigger`; the dump still has it on every UPDATE |
| `r3_jobs_content_digest.sql` | #649, 30 Dec 2026 | `jobs.content_digest`, `jobs_content_digest_update()`, `r3_jobs_content_digest_trigger` |
| `pjc_job_check.sql` | #670, 31 Dec 2026 | `jobs.last_confirmed_at`, table `job_check_days` |

- No migration is held (31 December 2026: 25 applied rows, 10 active, 0 held). Details: `docs/runbooks/schema-migrations.md`. `infra/schema.sql` and `apps/backend/tests/sql/crawl_schema.sql` are retired stubs.

## Refresh the baseline

1. Ask the owner once (read-only; no production DDL).
2. From the repo root: `& .\scripts\dump-schema-baseline.ps1`
3. Commit the updated `infra/schema_baseline.sql` with any CI/test fixes on a branch. CI applies the `[active]` files on top of the baseline and asserts each close-out file, and the ownership tests apply them too, so check both. Keep applied files byte-identical (checksum).

## Weekly drift check

1. Ask before the SSH session if none is already approved for the week.
2. `& .\scripts\check-schema-drift.ps1`
3. Exit 0 = live tables/columns/check **names** match the committed baseline plus the `[active]` migrations. Exit 1 = unexplained drift; do **not** auto-apply — investigate, then either refresh the baseline (intentional change) or fix production (unintentional).

### What the drift script does and does not compare

**Compares:** public table names; column names + nullability for tables present on both sides; check-constraint **names**.

**Expected from `[active]` (since #633):** the script also sends the `[active]` files. Tables, added columns and check names they create, such as the three S-2 tables, `jobs.content_digest`, `jobs.last_confirmed_at` and `job_check_days`, are listed under `expected_from_active` and do not fail the check.

**Does not compare (known blind spots):** column type text formatting, defaults, indexes, foreign keys, triggers, function bodies, privileges, RLS policies (stripped from the baseline for CI). A type-only or index-only production change can report `drift=ok`. The C-1 index and the C-3 and R-3 triggers are therefore invisible to it. After any intentional DDL, refresh the baseline with `dump-schema-baseline.ps1` rather than relying on the weekly check alone.

## CI

Backend CI ownership / lifecycle DB tests load `infra/schema_baseline.sql` into the PostgreSQL 17.6 service database (roles still from `infra/roles/`). In the same step `migrate.py apply` runs the `[active]` files on the baseline and CI asserts the C-1, S-2, C-3, R-3 and per-job check results; the ownership tests then rebuild the schema and apply those five files themselves. Migrations: see `docs/runbooks/schema-migrations.md` (T1-05).
