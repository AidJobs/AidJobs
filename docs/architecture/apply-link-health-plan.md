# Apply-link health plan

**Status:** PR 1 Done (PR #347 `daa81b6`). **PR 2 (admin Layer B probe) Done**, 5 December 2026 (PR #354 `237244d`; live-check Verified: 1524 open / 12 probed / all inconclusive / `time_budget`). Stream parked; schedule and §6 later. **Owner decision, 30 December 2026 (evening):** the per-job rule takes up the parked schedule and soft-404 expiry items for unconfirmed jobs only, after a separately approved contract section 6 amendment (`job-freshness-decisions-2026-12-30.md`, decision 2). **31 December 2026:** that amendment is approved and applied in contract §6 (`per-job-check-trial-2026-12-30.md`).  

**Goal:** catch broken Apply URLs early — both **construction mistakes** (central shape rules + CI) and **live dead pages** (read-only probes) — without inventing expiry (§6) in this step.

## What we already have

| Piece | Role | Gap |
| --- | --- | --- |
| Per-reader `apply_url` builders | Build links | Not shared; Workday was missing `/{site}` (fixed PR #343) |
| `contracts.validate` / `data_quality.validate_job` | Format, listing-page heuristics | No host-specific shape; no HTTP soft-404 |
| `core/link_validator.py` | Admin HEAD/GET via fetch policy, 24h cache | Treats 202 as valid; no body soft-404; not run on every crawl |
| Workday unit tests | Site-slug regression | Other ATS shapes not locked the same way |

## Design (recommended)

### Layer A — construction shapes (CI, no network)

One module `contracts/apply_url_shape.py`:

- Classify host family (workday, greenhouse, workable, bamboohr, personio, jobvite, icims, lever, teamtailor, successfactors-ish, un_careers, other).
- Return **shape issues** for known-bad patterns:
  - **Workday:** path’s first segment is `job` (missing board site). Optional: when `careers_url` is passed, require `/{site}/` from `workday_board`.
  - **Greenhouse constructed fallback:** must be `job-boards.greenhouse.io/{token}/jobs/{id}` when that form is used.
  - **Workable / BambooHR / Personio:** path must match the reader’s canonical pattern.
- HTML/own-site and absolute feed URLs: no invented prefix rule (trust `urljoin` + validate).
- Call from:
  1. Unit tests (fixtures + synthetic bad URLs).
  2. `DataQualityChecker.validate_job` as an **error** for Workday missing-site (prevents silent reintroduction in stored quality scores). Other families: warning-level or error only when pattern is definitive.

Do **not** rewrite URLs in this layer (readers remain the writers). Workday already prefixes site at read time.

### Layer B — live health (read-only script first)

Script `apps/backend/scripts/check_apply_links.py`:

- Default: **shape-only** over open jobs via `AIDJOBS_READONLY_DB_URL` (`transaction_read_only=on`, role `aidjobs_readonly`).
- `--probe`: sample GETs (cap per host, paced), classify:
  - `ok` — 200/3xx without soft-404 body/final
  - `hard_404` — HTTP 404 or Workday invalid-url redirect; owner decision 30 December 2026 adds HTTP 410 and a final URL path of `/vacancies/vacancy-not-found.aspx` (merged in #653 `d221f7f5`)
  - `soft_404` — 200 with known dead copy (`job not found`, `has been filled`, `error=true`, …)
  - `inconclusive` — 202/WAF, 429, 403, 405, timeout, TLS
- Prints counts by family and lists definitive failures. **Never writes** the database; never expires jobs.
- Optional later: admin button / scheduled job using the same classifier (own approve). The schedule: taken up by the per-job confirmation rule (contract §6 amendment of 31 December 2026) for unconfirmed jobs only.

### Out of scope (this plan’s PRs)

| Item | Why later |
| --- | --- |
| Soft-404 / closed-banner → expiry (§6) | Parked; contract decision. 30 December 2026: taken up for unconfirmed jobs only (`job-freshness-decisions-2026-12-30.md`); contract §6 amended 31 December 2026 |
| Merging all readers into one Apply-URL builder | Unnecessary; shapes cover the known failure class |
| Changing `link_validator` VALID_STATUS_CODES / soft-404 body parse in production cache | Separate; avoid false expires from WAF |
| Probing every open job every crawl | Too heavy / rate-limits (Nature 429) |

## Pull requests

### PR 1 (this step) — shapes + check script

1. `contracts/apply_url_shape.py` + tests.
2. Workday missing-site flagged in `data_quality.validate_job`.
3. `scripts/check_apply_links.py` (shape default; `--probe` optional).
4. Ledger + this plan status Building → Done on merge.
5. No production write; no Render schedule yet.

### PR 2 — admin gated probe — **Done**, 5 December 2026

Wired Layer B into Data Quality as a signed-in **Run probe** button (not a schedule). Shared classifier; GET via outbound; caps limit 25 / per_host 2 / delay 1s; in-process lock; time budget; **no DB write**, no expiry. Merged PR #354 `237244d`; live-check Verified (1524 / 12 / all inconclusive / `time_budget`). Optional schedule remains a later approve. Expiry remains under §6. Both are taken up by the per-job confirmation rule (contract §6 amendment of 31 December 2026) for unconfirmed jobs only.


## Acceptance (PR 1)

- Bad Workday `/job/…` fails shape tests and data_quality.
- Good Nature/WRI `/ExternalCareers|WRI/job/…` pass.
- Greenhouse / Workable / BambooHR / Personio canonical constructions have positive + negative tests.
- `check_apply_links.py` dry-run as readonly exits 0 when no shape failures; lists any that remain.
- Probe mode documents inconclusive vs definitive in output.
