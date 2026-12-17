# T2-05 Gate 8 FK promote (17 December 2026)

**Status:** Code path — `gate8_organisation_foreign_keys.sql` promoted from `held/` to `infra/migrations/` and listed under manifest `[active]` (after `gate8_organisations.sql`). **Not claimed applied in production until merge + Lightsail deploy succeeds.**

## Merge applies FK (same as #560)

`AIDJOBS_MIGRATE_DB_URL` is set on Lightsail (W-72). Merging this promote PR runs `migrate.py apply` then `check` on deploy, so **FK apply is merge-tied**. Do not claim FK live until after that deploy.

## Preflight completeness (Agent A, readonly, 17 Dec 2026)

- **N = 384** open US jobs under EIN-matched orgs (floor 100 met; M=40 already met).
- `organisation_id`: sources **143/143**; jobs **5088/5089**.
- Open US with `organisation_id` null: **0**.
- Tunnel closed at preflight.

### Single null `organisation_id` job

One non-US job remains null: **British Council** (`country` DZ). The FK SQL only adds `FOREIGN KEY … ON DELETE RESTRICT` — it does **not** set `NOT NULL` on `organisation_id`. Nullable FK columns allow NULL, so that row does not block apply. **Recommendation:** proceed without inventing an organisations row or backfilling that job.

## Out of scope for this PR

No Slice D cohort / hub code. No EIN re-apply. No crawl / reindex. No inventing org rows.

## Owner merge phrase

Merge the Gate 8 FK promote PR at approved head `509c8d3841abeff9ae2027be81d68e6a2c56a5a6` (merge-tied FK apply via Lightsail deploy because `AIDJOBS_MIGRATE_DB_URL` is set). If a follow-up commit lands on the branch before merge, use that tip instead.
