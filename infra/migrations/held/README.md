# Held migrations (T1-05 / W-70)

Files in this directory are **not** applied by `migrate.py apply` or by Lightsail deploy.

| File | Why held |
|---|---|
| `c1_jobs_source_id_index_rollback.sql` | Rollback companion for C-1; forward file is under `infra/migrations/` and `[active]`. `DROP INDEX CONCURRENTLY` (psql only, no `BEGIN`/`COMMIT`). Never listed in the manifest |
| `c3_jobs_tsv_trigger_columns.sql` / `c3_jobs_tsv_trigger_columns_rollback.sql` | C-3 (tech-debt close-out plan, 26 Dec 2026): `jobs_tsv_trigger` fires on `INSERT OR UPDATE OF title, org_name, description_snippet, mission_tags` (the only columns `jobs_tsv_update()` reads) instead of on every `UPDATE`; `CREATE OR REPLACE TRIGGER` in place, refusing if the function has changed. Needs its own named production-apply approval; then promote the forward file to `[active]` as below. The rollback stays here and is never listed in the manifest |
| `t204_us_state_rollback.sql` | Rollback companion for T2-04; forward file is under `infra/migrations/` and `[active]` (PR2). Never listed in the manifest |
| `t206_consecutive_empty_rollback.sql` | Rollback companion for T2-06; forward file is under `infra/migrations/` and `[active]`. Never listed in the manifest |
| `t208_apply_link_health_rollback.sql` | Rollback companion for T2-08 PR1; forward file is under `infra/migrations/` and `[active]`. Never listed in the manifest |
| `w69_d7_first_seen_rollback.sql` | Rollback companion for W-69 / D-7; never listed in the manifest |

**Promoted (no longer held):** `gate8_organisations.sql` (#560; applied 17 Dec 2026), `gate8_organisation_foreign_keys.sql` (#564; merge/deploy applies when `AIDJOBS_MIGRATE_DB_URL` is set — see `docs/architecture/t2-05-gate8-fk-promote-2026-12-17.md`) and `c1_jobs_source_id_index.sql` (C-1 promote, owner approved 27 Dec 2026; held by #623; the deploy's `migrate.py apply` builds `idx_jobs_source_id` `CONCURRENTLY` once, last in `[active]`).

To promote a held migration: move it to `infra/migrations/`, add its name under `[active]` in `manifest.txt` (in order), remove it from `[held]`, open a PR, and get a separate production-apply approval (and migrate role if not yet created).
