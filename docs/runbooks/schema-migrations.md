# Schema migrations (T1-05 / W-70)

Runner: `apps/backend/scripts/migrate.py`. Authority for shape remains `infra/schema_baseline.sql` (T1-04). This runner applies **only** files listed under `[active]` in `infra/migrations/manifest.txt`.

## Layout

| Path | Role |
|---|---|
| `infra/migrations/manifest.txt` | `[absorbed]` / `[active]` / `[held]` |
| `infra/migrations/*.sql` | Historical + future active files |
| `infra/migrations/held/` | **Never** auto-applied (Gate 8; W-69 rollback companion may remain here) |
| `infra/roles/05_migrate_role.sql` | Create `aidjobs_migrate` — **ask before production** |

## Commands

```text
python apps/backend/scripts/migrate.py check
python apps/backend/scripts/migrate.py apply
```

- `check` — exit 1 if `[active]` has pending work (or held/manifest mismatch). If `AIDJOBS_MIGRATE_DB_URL` is unset and `[active]` is empty, exits 0 (role not created yet).
- `apply` — creates `public.aidjobs_schema_migrations`, records absorbed checksums, applies `[active]` in order. Exit 2 if migrate URL missing.

URL: environment `AIDJOBS_MIGRATE_DB_URL`, or the same name in `apps/backend/.env` on the server. Never print it. Use `node scripts/env_check.mjs AIDJOBS_MIGRATE_DB_URL` for shape-only checks.

## Deploy

`lightsail_deploy.sh` runs `check`, then `apply` when the URL is set, **before** `systemctl restart`. Held migrations cannot ride a deploy.

## Production: migrate URL / role (separate approvals)

1. Ask the owner before any SSH that creates a role or sets `AIDJOBS_MIGRATE_DB_URL`.
2. Backup (weekly dump / confirm recent).
3. **First live applies of ALTER-on-existing-table DDL** (W-69, Gate 8): PostgreSQL requires table ownership. Until ownership is moved, put a **master/postgres** URL in `AIDJOBS_MIGRATE_DB_URL` for `migrate.py` only (not the app). Optional later: create `aidjobs_migrate` via `infra/roles/05_migrate_role.sql` and transfer ownership — still a separate approval.
4. First `apply` with empty `[active]` only creates `aidjobs_schema_migrations` and records absorbed checksums (no held SQL). Confirm with the owner before that first live `apply` if they want it gated.

## Promoting W-69 or Gate 8

1. Explicit owner apply approval (this PR does **not** apply them).
2. Move file(s) from `held/` to `infra/migrations/`.
3. Add name(s) under `[active]` (and remove from `[held]`).
4. PR + merge; deploy applies when migrate URL is set — or run `apply` once with approval.
5. **After `w69_d7_first_seen` apply:** restart the backend (deploy already restarts) so the in-process `d7_columns_ready` cache refreshes. Without a restart the process may keep treating D-7 as inert until it exits.

## Constraints

- Application must not run migrations.
- Phase B restore drill not approved here.
- Do not re-run absorbed files on a database built from the baseline.
