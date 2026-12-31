# Schema migrations (T1-05 / W-70)

Runner: `apps/backend/scripts/migrate.py`. Authority for shape remains `infra/schema_baseline.sql` (T1-04). This runner applies **only** files listed under `[active]` in `infra/migrations/manifest.txt`.

## Layout

| Path | Role |
|---|---|
| `infra/migrations/manifest.txt` | `[absorbed]` / `[active]` / `[held]` |
| `infra/migrations/*.sql` | Historical + future active files |
| `infra/migrations/held/` | **Never** auto-applied (rollback companions may remain here; Gate 8 orgs + FK, C-1, S-2, C-3, R-3 and the per-job check are under `[active]`) |
| `infra/roles/05_migrate_role.sql` | Create `aidjobs_migrate` — **ask before production** |

### State on 31 December 2026

Manifest: 15 `[absorbed]`, 10 `[active]`, 0 `[held]`. Production's tracking table has 25 applied rows and `pending_active=[]`. `held/` holds only rollback companions and its `README.md`.

The five earlier `[active]` files are `t204_us_state.sql`, `gate8_organisations.sql`, `gate8_organisation_foreign_keys.sql`, `t206_consecutive_empty.sql` and `t208_apply_link_health.sql`. The four close-out migrations and the per-job check follow them, each promoted from `held/` and applied by its merge's deploy:

| File | Held by | Promoted | Applied (UTC) | What it did |
|---|---|---|---|---|
| `c1_jobs_source_id_index.sql` | #623 | #626 | 27 Dec 2026 09:05:13 | Built `idx_jobs_source_id` |
| `s2_safety_tables.sql` | #628 | #633 | 27 Dec 2026 21:40:07 | Created `scheduler_lease`, `catalogue_signals`, `crawl_requests` |
| `c3_jobs_tsv_trigger_columns.sql` | #627 | #634 | 27 Dec 2026 22:05:06 | Narrowed `jobs_tsv_trigger` to insert and updates of the four search columns |
| `r3_jobs_content_digest.sql` | #643 | #649 | 30 Dec 2026 01:01:20 | Added `jobs.content_digest`, its function and `r3_jobs_content_digest_trigger`; no backfill |
| `pjc_job_check.sql` | #667 | #670 | 31 Dec 2026 16:22:41 | Added nullable `jobs.last_confirmed_at` and empty `job_check_days`; `MODE` stayed `report` |

The header comments of the S-2, C-3 and R-3 files still say "HELD". They are applied all the same. Leave those comments alone: `migrate.py` compares a checksum of the whole file, so any edit makes `apply` and `check` refuse and stops the deploy.

Pre-apply checks, rollback steps and the R-3 backfill (a later step with its own approval, moved on 31 December 2026 to the incremental-pass step before 10,000 jobs) are in `infra/migrations/held/README.md`.

## Commands

```text
python apps/backend/scripts/migrate.py check
python apps/backend/scripts/migrate.py apply
```

- `check` — exit 1 if `[active]` has pending work (or held/manifest mismatch). If `AIDJOBS_MIGRATE_DB_URL` is unset and `[active]` is empty, exits 0 (role not created yet).
- `apply` — creates `public.aidjobs_schema_migrations`, records absorbed checksums, applies `[active]` in order. Exit 2 if migrate URL missing.

URL: environment `AIDJOBS_MIGRATE_DB_URL`, or the same name in `apps/backend/.env` on the server. Never print it. Use `node scripts/env_check.mjs AIDJOBS_MIGRATE_DB_URL` for shape-only checks.

## Deploy

`lightsail_deploy.sh` runs `apply` when the URL is set, then `check`, **before** `systemctl restart` (since S-5: crawler stop, website restart, health check, crawler start). Apply-first is required: `check` fails closed when the tracking table is absent or `[active]` work is still pending, so a pre-apply check aborts first-time bootstrap (W-72 production hit). After apply, `check` must exit 0 or the deploy stops (no restart). Held migrations cannot ride a deploy. If the URL is unset, apply is skipped (exit 2); `check` still runs and fails closed when `[active]` is non-empty.

## Production: migrate URL / role (separate approvals)

1. Ask the owner before any SSH that creates a role or sets `AIDJOBS_MIGRATE_DB_URL`.
2. Backup (weekly dump / confirm recent).
3. **First live applies of ALTER-on-existing-table DDL** (W-69, Gate 8): PostgreSQL requires table ownership. Until ownership is moved, put a **master/postgres** URL in `AIDJOBS_MIGRATE_DB_URL` for `migrate.py` only (not the app). Optional later: create `aidjobs_migrate` via `infra/roles/05_migrate_role.sql` and transfer ownership — still a separate approval.
4. First `apply` with empty `[active]` only creates `aidjobs_schema_migrations` and records absorbed checksums (no held SQL). Confirm with the owner before that first live `apply` if they want it gated.

## Promoting a held migration (e.g. Gate 8)

1. Explicit owner apply approval (W-69 / D-7 applied under W-72; Gate 8 organisations under #560; Gate 8 FK promote is merge-tied when migrate URL is set — see `docs/architecture/t2-05-gate8-fk-promote-2026-12-17.md`; C-1 `idx_jobs_source_id`, S-2 and C-3 promotes, owner approved 27 December 2026, the R-3 promote, with its separate production approval on 30 December 2026, and the per-job check promote #670, with its separate production approval after a backup on 31 December 2026, are merge-tied the same way; see the table above).
   - A file that uses `CREATE INDEX CONCURRENTLY` (C-1) must have no `BEGIN`/`COMMIT`: the runner applies it with `psql -f` outside any transaction. If the build fails, the deploy stops before the restart and leaves an INVALID index; the file drops such a leftover and rebuilds on the next deploy.
   - A new trigger on `jobs` must be reviewed against R-3: an unknown BEFORE row trigger turns the change-only catalogue pass off.
2. Move file(s) from `held/` to `infra/migrations/`.
3. Add name(s) under `[active]` (and remove from `[held]`).
4. PR + merge; deploy **applies then checks** when migrate URL is set — or run `apply` once with approval.
5. **After apply of DDL that writers gate on:** restart the backend (deploy already restarts both units) so in-process readiness caches (e.g. `d7_columns_ready`) refresh.

## Deprecated hand-migration scripts

Do **not** use these for production increments. Canonical path is `migrate.py` (above). Legacy one-offs remain for archaeology only:

- `apps/backend/scripts/apply_phase2_migration.py`
- `apps/backend/scripts/apply_phase4_migration.py`
- `apps/backend/scripts/apply_phase4_quality_migration.py`
- `apps/backend/scripts/apply_country_city_migration.py`
- `apps/backend/scripts/apply_country_city_migration_fast.py`
- `apps/backend/scripts/check_migrations.py`
- `apps/backend/scripts/check_migration_status.py`

`apply_sql.py` stays for **local greenfield** (baseline + seeds), not production ALTER.

## Constraints

- Application must not run migrations.
- Phase B restore drill not approved here.
- Do not re-run absorbed files on a database built from the baseline.
- Do not edit an applied file, comments included (checksum refusal).
- **Schema baseline refresh after W-72** (include `first_seen_at` / `working_end_at`, absorb `w69_d7_first_seen` into `[absorbed]`) is this PR after an owner-approved read-only dump.
- **Dedicated `aidjobs_migrate` role:** optional later; production still uses direct RDS master URL for migrate (W-72).
