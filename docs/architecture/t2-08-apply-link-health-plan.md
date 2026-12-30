# T2-08 — Persist apply-link health (`last_checked_at` / `link_status`) + admin review

**Date:** 19 December 2026  
**Status:** Plan approved. **PR1 Done** (#596, squash `2424b7e7`): empty columns applied. **PR2 persist + admin review still open** (unstarted until the post-#596 docs merge unless the control room says otherwise).  
**Scope:** Investigate + plan only. No build in this chat. No production crawl / reindex / EIN / host deletes / throwaway / probe schedule / DDL apply.  
**Live tip at investigate:** `2d2271e8` (PR #591 T6-04).  
**Debt row:** `technical-debt-plan.md` T2-08 — *Apply-link health is not stored; dead links are not acted on.* Cite: `apply_link_probe.py`; DM-16 (A). Action: *Persist `last_checked_at` and `link_status`; use for review.* Needs first: T1-02, T1-05 (both Done). Regression risk: Low.  
**Success-oriented:** columns on `jobs` + admin review use of those columns. Soft-404 / closed-banner → expiry remains parked under contract §6 (own approve later). The schedule and that expiry are taken up by the per-job confirmation rule (contract §6 amendment of 31 December 2026) for unconfirmed jobs only; its approved build reuses both columns (`per-job-check-trial-2026-12-30.md`).

---

## 1. Current state (verified at tip `2d2271e8`)

### 1.1 Probe path — report only; results discarded

| Piece | Path | Writes jobs? |
| --- | --- | --- |
| Classifier | `contracts/apply_url_probe.py` — labels `ok` / `hard_404` / `soft_404` / `inconclusive`; `DEFINITIVE_LABELS` = hard+soft 404 | No |
| Core probe | `core/apply_link_probe.py` — paced sample GETs via outbound `fetch_url`; docstring and `run_apply_link_probe` return a report dict only | **No** (`Never writes the database`) |
| Admin API | `POST /api/admin/data-quality/apply-link-probe` in `app/crawler_admin.py` — loads open jobs SQL, runs probe, returns JSON | **No** (read + outbound only) |
| Admin UI | `apps/frontend/app/admin/data-quality/page.tsx` — “Run probe” button; toast “report only”; keeps `probeReport` in React state | **No** (refresh loses the sample) |
| CLI | `scripts/check_apply_links.py` — shape-only default; optional `--probe`; requires `aidjobs_readonly` | **No** (read-only by design) |

How results are discarded today: the probe returns counts + a capped `definitive[]` list to the HTTP client; nothing `UPDATE`s `jobs`. Closing or reloading Data Quality clears the in-memory report. Operators cannot filter or re-open dead links later.

### 1.2 Schema — no job-level health columns

`infra/schema_baseline.sql` `public.jobs` has `apply_url` and many quality fields (`needs_review`, `quality_*`, `data_quality_*`) but **no** `last_checked_at` and **no** `link_status` (confirmed by baseline CREATE TABLE and repo grep).

Related but **not** T2-08:

| Existing | Role | Why it does not close T2-08 |
| --- | --- | --- |
| `public.link_validations` | URL-keyed 24h cache for `core/link_validator.py` (admin HEAD/GET; boolean `is_valid`) | Not job-scoped; no probe labels (`hard_404` / `soft_404`); not wired to Jobs review filters; Layer B probe does not write it |
| Apply-link health PR 1–2 (`apply-link-health-plan.md`) | Shapes + admin Layer B probe | Explicitly parked persistence / schedule / expiry |

### 1.3 Admin review surface today

`apps/frontend/app/admin/jobs/page.tsx` + `app/job_management.py` list/filter by `needs_review`, quality scores, status, etc. SELECT list includes `apply_url` but not any link-health columns. Dead Apply URLs from a probe sample never enter this queue.

### 1.4 DM-16

Debt cites **DM-16 (A)** as the audit finding that health is not a stored job attribute (same DM family as T2-15 deadline storage gaps). No separate DM-16 essay in-repo; the actionable text is the T2-08 row itself.

### 1.5 Dependencies

| Need | Status |
| --- | --- |
| T1-02 backup / restore path | Done (Phase B snapshots on) |
| T1-05 migration runner | Done — `apps/backend/scripts/migrate.py` + `infra/migrations/manifest.txt`; deploy apply-then-check when `AIDJOBS_MIGRATE_DB_URL` is set (W-72) |

---

## 2. Recommended design

### 2.1 Columns on `jobs` (debt names)

Add nullable columns matching the debt wording:

| Column | Type | Meaning |
| --- | --- | --- |
| `last_checked_at` | `timestamptz` | When Layer B last classified this job’s Apply URL (UTC). Null = never probed (or cleared after URL change — see below). |
| `link_status` | `text` | Last probe label: `ok` \| `hard_404` \| `soft_404` \| `inconclusive`. Null when never probed. |

**CHECK** (recommended): `link_status IS NULL OR link_status IN ('ok','hard_404','soft_404','inconclusive')` so writers cannot invent labels.

**Index (recommended):** partial index on `link_status` where status is definitive and job is open-ish, e.g. `WHERE link_status IN ('hard_404','soft_404')`, so admin review filters stay cheap. Exact predicate can match `open_jobs_sql` if the filter query already scopes open jobs.

**COMMENT ON COLUMN** must state these are Apply-link Layer B fields (not crawl `last_seen_at`, not `link_validations.validated_at`).

**Do not** reuse `link_validations` as the review source of truth: debt asks for job columns; review is per job row; probe labels differ from boolean `is_valid`.

### 2.2 Who writes (build later)

| Writer | Behaviour |
| --- | --- |
| Admin Apply-link probe (`run_apply_link_probe` + admin route) | After each successful probe of a job id, **persist** `link_status` + `last_checked_at = now()` for that id. Keep returning the report JSON. Use a short, audited UPDATE path (named helper), not ad-hoc SQL in the route. |
| `check_apply_links.py --probe` | **Stay read-only** (readonly role). Do not teach the CLI to write. |
| Crawl / persist / expiry | **Out of scope** for T2-08 success. No automatic expire from `hard_404`/`soft_404` (§6 parked). Expiry: taken up by the per-job confirmation rule (contract §6 amendment of 31 December 2026) for unconfirmed jobs only. |
| Scheduled probe | **Out of scope** (own approve; prior health plan already parked schedule). Taken up by the per-job confirmation rule (contract §6 amendment of 31 December 2026) for unconfirmed jobs only. |

**URL change hygiene (recommend):** when `persist` (or other allowed writers) changes `apply_url`, set `link_status` and `last_checked_at` back to NULL so stale definitive failures do not stick to a new URL. Call this out in the build PR; implement in the same code PR as the writer if cheap, else a tight follow-up before relying on review filters.

**Inconclusive:** still persist (operators need “last checked” and WAF noise visibility). Review default filter should highlight **definitive** dead only (`hard_404` / `soft_404`), not bury the queue in inconclusive.

### 2.3 Admin review use (success criterion)

Minimum for “use for review”:

1. **Jobs admin** (`/admin/jobs`): show `link_status` + `last_checked_at` on the row / detail; add a filter “Apply link dead” (or multi-select of definitive statuses). Backend list endpoint selects and filters the new columns.
2. **Data Quality probe panel:** after a run, keep the live sample table **and** state that results were written; optional link “Open dead Apply links in Jobs” with the filter pre-applied.

Do **not** flip `needs_review=true` automatically in v1 unless product wants every soft/hard 404 in the existing review checkbox — **recommend separate filter** so quality-score noise and link health stay separable. Optional later: set `needs_review` only for definitive labels (own approve if behaviour change is surprising).

### 2.4 Migration approach (name now; do not apply in this docs PR)

Follow T1-05 / runbook `docs/runbooks/schema-migrations.md`:

1. Add `infra/migrations/t208_apply_link_health.sql` (name aligned with `t204_*` / `t206_*`):
   - `BEGIN;` / `SET LOCAL lock_timeout = '5s';`
   - `ALTER TABLE public.jobs ADD COLUMN IF NOT EXISTS last_checked_at timestamptz;`
   - `ALTER TABLE public.jobs ADD COLUMN IF NOT EXISTS link_status text;`
   - CHECK constraint (idempotent `DO $$ … $$` pattern like `t204_us_state.sql`)
   - COMMENTs + partial index
   - `COMMIT;`
2. Companion rollback under `infra/migrations/held/t208_apply_link_health_rollback.sql` (not listed in manifest).
3. List the file under `manifest.txt` **`[active]`** only when the build PR is ready to land (merge with migrate URL set applies on Lightsail deploy).
4. **Application must not** run DDL. No hand scripts; do not revive `migrate_link_validations.py`-style one-offs.
5. Empty columns only on apply — **no** production probe backfill in the DDL PR. First values come from later admin probe runs (operator-driven) after code that writes is live.
6. Independent review required for schema change (ledger convention). Named-head merge approval before production apply via deploy.

This docs PR does **not** add the SQL file or touch the manifest.

### 2.5 Out of scope

| Item | Why |
| --- | --- |
| Probe schedule / cron | Parked; own approve. Taken up by the per-job confirmation rule (contract §6 amendment of 31 December 2026) for unconfirmed jobs only |
| Soft-404 → expiry / mass-close | Contract §6. Expiry: taken up by the per-job confirmation rule (contract §6 amendment of 31 December 2026) for unconfirmed jobs only |
| Production probe census as part of plan or build verify | Rate limits / WAF; operator button only unless asked |
| Crawl-time probing of every job | Explicitly rejected in older health plan |
| Merging Layer A shape errors into `link_status` | Shape is construction-time; keep Layer B labels |
| Rewriting `link_validator` / `link_validations` | Separate cache; do not conflate |
| Debt-register / ledger Now tip edits | Control-room / other agents |

---

## 3. Build order / PRs (after approve-build)

Work from a new worktree on `origin/main` after the approve phrase below. One merge at a time.

| PR | Contents | Why |
| --- | --- | --- |
| **PR 1 — DDL** | `t208_apply_link_health.sql` + manifest `[active]` + rollback held + tests that baseline+migrate shape includes columns (CI ownership pattern) | Columns empty and safe; deploy applies via migrate runner |
| **PR 2 — Persist + admin review** | Probe UPDATE helper; admin API writes after probe; Jobs list/filter/display; Data Quality copy; unit/API tests; URL-change clear if included | Delivers debt success: stored health + review use |

Independent review on both (schema always; write path + admin). Merge only with named head approval. No crawl / reindex / EIN / host deletes / throwaway as part of verify unless the user asks.

**Approve-build** authorises implementing PR 1 then PR 2 as above; each merge still needs its own named-head approval.

---

## 4. Risks

| Risk | Mitigation |
| --- | --- |
| Ambiguous column names vs crawl timestamps | COMMENTs; UI labels “Apply link status / last checked”; docs cross-link Layer B |
| WAF → many `inconclusive` rows | Persist them; default review filter = definitive only |
| Stale status after Apply URL rewrite | Clear columns on `apply_url` change |
| Merge applies DDL immediately (migrate URL set) | DDL PR description states apply-on-deploy; backup/T1-02 already Done; owner named-head merge |
| Confusing with `link_validations` | Plan + code comments: job columns are review SoT for Layer B |
| Accidental expiry from status | Explicitly no expiry in T2-08; tests assert probe writer does not call expiry |

Regression risk remains **Low** as in the debt row if scope stays columns + review (no schedule, no expiry).

---

## 5. Owner approval

Exact phrase to approve this plan (investigate + design only; authorises the follow-on build chat to implement **PR 1** then **PR 2** as above, each merge still named-head):

**Approve build T2-08 (persist apply-link last_checked_at / link_status + admin review)**

Does **not** approve: merge of a build PR, production DDL outside the migrate-on-deploy path of an approved build merge, probe schedule, expiry from dead links, production crawl/reindex/EIN/host deletes/throwaway, or debt-register / T7-03 edits.

---

## 6. Path of this plan file

`docs/architecture/t2-08-apply-link-health-plan.md`  
Worktree: `c:\Users\DELL\Documents\AidJobs App\AidJobsGit-t2-08-plan`  
Branch: `docs/t2-08-plan` @ `2d2271e8`

---

## 7. Record (after #596 PR1)

- **Landed:** PR #596 squash `2424b7e7` at approved head `32adafeb`. Active migration `t208_apply_link_health.sql`; held rollback not applied. Empty nullable `jobs.last_checked_at timestamptz` and `jobs.link_status text`; CHECK + partial index.
- **Deploy:** Lightsail apply `t208_apply_link_health.sql` ok; `applied_rows=20 pending_active=[]`; Deployed `2424b7e7`. Healthz `status: ok`, `search_index: ready`, `git_sha: 2424b7e7`.
- **Read-only DB:** `aidjobs_readonly`, `transaction_read_only=on`. Both columns present and nullable. Non-null counts **0 / 0** of **5381** jobs (no probe backfill).
- **Leftover:** PR2 persist after admin probe + Jobs review filter/display. No schedule, no expiry from dead links. Columns stay empty until PR2 writers run.
