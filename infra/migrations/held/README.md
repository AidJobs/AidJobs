# Held migrations (T1-05 / W-70)

Files in this directory are **not** applied by `migrate.py apply` or by Lightsail deploy.

| File | Why held |
|---|---|
| `gate8_organisations.sql` / `gate8_organisation_foreign_keys.sql` | Gate 8 / T2-05 — needs its own apply approval after a read-only check |
| `w69_d7_first_seen.sql` (+ rollback) | W-69 / D-7 columns — code is live but inert until columns exist; apply needs explicit owner approval |

To promote a held migration: move it to `infra/migrations/`, add its name under `[active]` in `manifest.txt` (in order), remove it from `[held]`, open a PR, and get a separate production-apply approval (and migrate role if not yet created).
