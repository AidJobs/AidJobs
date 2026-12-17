# Held migrations (T1-05 / W-70)

Files in this directory are **not** applied by `migrate.py apply` or by Lightsail deploy.

| File | Why held |
|---|---|
| `gate8_organisation_foreign_keys.sql` | Gate 8 / T2-05 FK — **still held.** Apply only after organisations DDL is live and backfill counts are checked. Do not promote to `[active]` or apply in production in the Slice B promote PR. Organisations DDL (`gate8_organisations.sql`) was promoted to `infra/migrations/` + `[active]` (Slice B); awaiting Gate 8 DDL apply via merge/deploy (migrate URL set). |
| `t204_us_state_rollback.sql` | Rollback companion for T2-04; forward file is under `infra/migrations/` and `[active]` (PR2). Never listed in the manifest |
| `w69_d7_first_seen_rollback.sql` | Rollback companion for W-69 / D-7; never listed in the manifest |

To promote a held migration: move it to `infra/migrations/`, add its name under `[active]` in `manifest.txt` (in order), remove it from `[held]`, open a PR, and get a separate production-apply approval (and migrate role if not yet created).
