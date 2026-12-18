# T2-06 — Source health: empty / sharp drop / infra vs source / paused retry

**Date:** 18 December 2026  
**Scope:** Investigate + plan only. No build in this chat. No production crawl / reindex / EIN / DB writes.  
**Live tip at investigate:** `7dd0fbbf` (PR #574 T7-01b).  
**Debt row:** `technical-debt-plan.md` T2-06 — *A source that goes silently empty is only a "warn"; never paused or flagged; infrastructure errors counted against sources can pause them for days with no retry.* Cited files (stale line for crawler; see §1.1): `simple_crawler.py:350`, `orchestrator.py:796`; CR-02, CR-12, FM-20 (A). Action: *"Zero jobs / sharp drop" line in the mail; three empty crawls = failure; separate infrastructure from source failures; weekly retry of paused sources.* Regression risk: Low–medium.  
**Agent:** C (this plan). Agent B owns T2-07 duplicate-rate mail lines — coordinate only (§5).

---

## 1. Current state (verified at tip `7dd0fbbf`)

### 1.1 Live paths vs debt-plan cites

| Debt cite | Live at tip | Role |
|---|---|---|
| `simple_crawler.py:350` | **Stale.** Line 350 is PageUp URL encoding. Zero-job warn is `_listing_outcome` at **`crawler_v2/simple_crawler.py:375–378`** (`return 'warn', 'No jobs found'`). Same helper used by `api_crawler.py` and `rss_crawler.py`. | Empty catalogue → warn |
| `orchestrator.py:796` | **Still correct.** `_update_source` at **`orchestrator.py:794–857`**; auto-pause at `failures >= 5` (845–847). | Failure streak → pause |

Canonical modules for this debt:

- Listing outcome / empty warn: `apps/backend/crawler_v2/simple_crawler.py` (`_listing_outcome`)
- Sharp-drop canary (notes only): `apps/backend/contracts/canary.py` (`evaluate`, half-drop when previous kept ≥ 5)
- Finish / pause / schedule: `apps/backend/orchestrator.py` (`_finish`, `_update_source`, `_due_sources`)
- Daily mail: `apps/backend/app/crawl_health.py` (shared with T2-07 — see §5)
- Health score (scheduling priority only): `apps/backend/app/source_health.py`

### 1.2 Zero-job path — warn only; never pause

1. After a successful listing read with **0 jobs**, `_listing_outcome(0, …)` returns status **`warn`**, message **`No jobs found`** (HTML/API/RSS).
2. Canary may append notes (marks present but no rows, etc.); status stays whatever `_listing_outcome` set.
3. `_finish` maps terminal status: only `fail` / `failed` → `outcome="fail"`; **`warn` and `ok` → `outcome="success"`** (`orchestrator.py` ~1084–1093).
4. On success, `_update_source` **resets `consecutive_failures` to 0**. Empty warns therefore **never** approach the pause threshold.
5. Daily mail: `warn` lands in the **Partial** bucket (`classify_sources`), mixed with listing-incomplete warns. There is **no** dedicated “Zero jobs / sharp drop” section.

Fetch refusals (non-200, challenge, stop) return **`failed`** with a refusal/HTTP message (`simple_crawler.py` ~3036–3059) — those *do* count toward pause. That is a different path from “listing read OK, zero jobs.”

### 1.3 Sharp drop — canary notes only; often invisible in mail

`contracts/canary.py` (W-35): if previous kept ≥ 5 and current kept &lt; half, append  
`kept rows N less than half of previous P` via `canary_append_message`. Documented as **warning notes only** — never changes crawl status, counts, schedule, or lifecycle.

Consequence: a complete listing that drops from e.g. 20 → 8 jobs stays status **`ok`**. Mail classification keys on `last_crawl_status` / `listing_complete` / refusal regex / overdue / half-match — **not** canary text. So a sharp drop with `ok` + complete listing **does not appear** in Partial or Failed. Operator silence matches the debt complaint.

### 1.4 Infrastructure vs source failures — not separated

Anything finishing as `fail` / `failed` increments one counter (`consecutive_failures`). After **5**, active → **`paused`** with message suffix `(auto-paused after 5 failures)`.

Examples that share that counter today:

| Kind | Typical status | Counts toward pause? |
|---|---|---|
| Empty listing (0 jobs, HTTP 200) | `warn` | **No** (success outcome) |
| Listing partial / shortfall | `warn` | **No** |
| Exception in `crawl_source` / crawler | `fail` / `failed` | **Yes** (DB blip, bug, timeout wrapper) |
| HTTP refuse / WAF / challenge | `failed` + `refused` | **Yes** (+ 24h `REFUSAL_WAIT` floor) |
| Expired lock takeover | `fail` | **Yes** |
| Unknown source type | `failed` | **Yes** |

There is **no** `failure_class` / infra flag. A string of transient infrastructure errors can auto-pause a healthy source; recovery is manual.

### 1.5 Paused sources — no scheduled retry

- `_due_sources` selects **`WHERE status = 'active'`** only (`orchestrator.py` ~472–476). Paused sources are never due.
- Admin may **manually** crawl a paused source (`crawler_admin.py` comment: paused may run; deleted/pending blocked).
- Admin may PATCH `status` to `active` (`sources.py` `EDITABLE_STATUSES`). Patch does **not** clear `consecutive_failures`; one further fail while still ≥ 5 re-pauses immediately.
- **No weekly (or any automatic) unpause / probe** of paused sources exists.

### 1.6 Daily crawl-health mail today

`app/crawl_health.py` (W-39 D1), once per UTC day from `scheduler_loop`:

Sections today: Failed · Partial (listing incomplete or warn) · Refused / challenge · Overdue vs target · Half-matched · optional D-7 block.

`load_source_health_rows` does **not** load `found`, `valid_count`, or canary fields — only status/message + listing lifecycle columns. Tests: `tests/test_crawl_health.py`.

---

## 2. Recommended design

Keep W-35 canary as notes on the crawl message; promote empty / sharp-drop / pause behaviour so operators and the scheduler act.

### 2.1 Daily mail — “Zero jobs / sharp drop” section (Agent C owns)

In `crawl_health.py` (same compose path as D-7 append):

1. Extend `load_source_health_rows` to pull latest finished run’s **`found`** (and keep `last_crawl_message`).
2. New bucket(s), rendered as one section titled **Zero jobs / sharp drop**:
   - **Zero jobs:** `found = 0` and status in (`ok`, `warn`) **or** message matches `No jobs found` (exclude pure `fail`/`failed` fetch failures — those stay under Failed / Refused).
   - **Sharp drop:** message contains canary half-drop phrase (`less than half of previous`), **or** (preferred once data is loaded) recompute: previous kept ≥ 5 and current kept &lt; half from crawl_logs columns (`valid_count` + `observed`). Recompute is more reliable than string match.
3. Leave existing Partial section for listing-incomplete / other warns; **do not** remove zero-job rows from Partial in the first PR if that double-lists — prefer first PR that adds the dedicated section and a follow-up PR that de-dupes Partial membership (or do both in one PR with tests). **Recommendation:** one PR — dedicated section + exclude those labels from Partial so the mail stays scannable.
4. Empty categories still print `(none)` (existing convention).

**Do not** invent duplicate-rate lines here (T2-07 / Agent B).

### 2.2 Three consecutive empty crawls = failure

Define **empty crawl** as: successful listing read with `found = 0` (today’s `_listing_outcome` warn path), not a refused fetch.

**Recommendation (minimal, explicit streak):**

- Add `sources.consecutive_empty` (integer, default 0) **or** derive from last N finished non-enrich crawl_logs (`found = 0` and status `warn`/`ok`). Prefer a **column** so pause/mail logic does not re-scan logs on every finish (matches `consecutive_failures` / `consecutive_nochange`).
- On empty success: `consecutive_empty += 1`; do **not** reset `consecutive_failures`.
- On non-empty success (`found > 0`): `consecutive_empty = 0`.
- On hard fail: leave empty streak unchanged (or reset — **recommend leave unchanged** so infra noise does not wipe an empty streak).
- When `consecutive_empty >= 3`: treat as **source failure for pause purposes** — set terminal status to `fail` (or keep `warn` on the log but pass `outcome="fail"` with a clear message `Empty listing three times in a row`), increment `consecutive_failures`, and append reason. Prefer **one counted failure per third empty** (not jumping straight to pause unless failures already high). Debt text “= failure” means **counts as a failure outcome**, not necessarily immediate pause.
- Tests: unit for streak math; DB/finish test that three empties produce a fail outcome and Partial/Zero-jobs mail visibility.

### 2.3 Separate infrastructure from source failures

Introduce a small **failure class** on the finish path (result dict + optional column later):

| Class | Examples | Toward `consecutive_failures` / auto-pause? | Mail |
|---|---|---|---|
| `source` | Empty×3 (above); parser/unknown type; consistent 404 listing gone | **Yes** | Failed / Zero-jobs as appropriate |
| `infra` | DB connect blips, unexpected exceptions without refuse, process timeout without WAF mark | **No** (or separate `consecutive_infra` with higher bar) | New or Failed-with-tag “Infrastructure” |
| `refusal` | Existing `refused` / WAF / HTTP 202/429 | Keep today’s **24h floor**; **recommend:** still count toward pause **or** use a dedicated refusal streak — **recommend keep counting** (employer block is actionable) but label mail under Refused (already) |

**Recommendation:** infra failures **do not** increment `consecutive_failures` and **never** alone auto-pause. Log them; optionally lengthen `next_run_at` mildly. Source + refusal keep pause-after-5. Classify in `_finish` / `crawl_source` exception handler via helpers (message/exception type + `refused` flag), with tests for each class. Default unknown exceptions → **infra** (fail closed toward *not* pausing wrongly).

### 2.4 Weekly retry of paused sources

- Scheduler addition (orchestrator): once per UTC week (claim table or `paused_retry_at`), select sources with `status = 'paused'` whose `updated_at` / last pause is ≥ 7 days ago (or always weekly regardless), set **`next_run_at = NOW()`** and **`status = 'active'`** for a **single probe**, clearing or flooring `consecutive_failures` to **4** max so one fail re-pauses, or clear to 0 for a clean probe — **recommend clear to 0** on weekly retry and stamp message `weekly paused retry`.
- Cap concurrency (e.g. max N paused retries per day) so a mass pause event does not stampede.
- Manual pause (admin) vs auto-pause: **recommend retry both** unless `last_crawl_message` lacks auto-pause marker *and* admin set a “hold” — out of scope for v1; retry all paused except deleted/pending.
- Mail: optional one-liner under a small “Paused retried” note in crawl_health when the weekly pass ran (nice-to-have; can be PR 2).

### 2.5 Out of scope

- T2-07 identity / duplicate-rate mail (Agent B).
- Changing canary thresholds (`_MIN_PREVIOUS = 5`) unless tests demand it.
- Debt-register / T7-03 edits (separate agents).
- Production crawl / reindex / EIN / DB writes in the plan or docs PR.

---

## 3. Build order / PRs

Work from a new worktree on `origin/main` after approve-build. One merge at a time.

| PR | Contents | Why this order |
|---|---|---|
| **PR 1 — Mail visibility** | `crawl_health.py` + tests: Zero jobs / sharp drop section; extend row load; de-dupe vs Partial | Safe, observable, no scheduler behaviour change |
| **PR 2 — Empty×3 → failure** | Migration `consecutive_empty` (or equivalent); `_update_source` / `_listing_outcome` finish wiring; tests | Depends on clear empty definition; mail already shows empties |
| **PR 3 — Infra vs source** | Failure class on finish; pause only for source/refusal; tests | Stops false pauses before weekly retry unsticks them |
| **PR 4 — Weekly paused retry** | Scheduler claim + activate capped set; optional mail line; tests | Last so classification is trustworthy |

Independent review on each code PR; merge only with named head approval. No crawl of production as part of verify unless the user asks.

---

## 4. Risks

| Risk | Mitigation |
|---|---|
| Seasonally empty boards (real 0 jobs) trip empty×3 | Require listing_complete / HTTP 200 path only; mail first (PR 1) so operators see volume before enabling fail (PR 2); consider allowlist later if needed |
| Sharp-drop false positives on first crawl after reader change | Keep canary `_MIN_PREVIOUS = 5`; skip when previous unknown |
| Infra misclassified as source → wrong pause | Default unknown → infra; explicit source markers only |
| Weekly retry re-opens abusive/WAF sources | Keep `REFUSAL_WAIT` on refuse; cap daily retries; refusal still visible in mail |
| Collision with T2-07 in `crawl_health.py` | §5 ownership; sequential merges if both touch compose |
| Stale debt line numbers | This plan records live lines; optional later TD cite fix (not this PR) |

Regression risk remains **Low–medium** as in the debt row: mail-only is low; finish/pause/scheduler changes are medium and need DB tests.

---

## 5. Collision with Agent B (T2-07)

| Item | Owner |
|---|---|
| Shared module | **`apps/backend/app/crawl_health.py`** (`classify_sources`, `compose_message`, `load_source_health_rows`, `run_crawl_health_once`) |
| Agent C (T2-06) | **Zero jobs / sharp drop** section; empty×3 failure behaviour; infra vs source classification; weekly paused retry; any Partial de-dupe for empty/drop rows |
| Agent B (T2-07) | **Duplicate-rate** lines / identity safeguards in the same mail — reference B’s plan; **do not rewrite** duplicate metrics in T2-06 builds |
| Coordination | If both land compose changes, merge one first; second rebases. Prefer additive sections (D-7 style append) to reduce conflict |

---

## 6. Owner approval

Exact phrase to approve this plan (investigate + design only; authorises the follow-on build chat to implement **PR 1** as above, then PR 2–4 each with their own usual merge approval naming the head):

**Approve build T2-06 (source health empty/drop/pause)**

Does **not** approve: merge of a build PR, production crawl/reindex/EIN/DB writes, T2-07 duplicate mail work, or debt-register / T7-03 edits.

---

## 7. Path of this plan file

`docs/architecture/t2-06-source-health-plan.md`  
Worktree: `c:\Users\DELL\Documents\AidJobs App\AidJobsGit-t2-06-plan`  
Branch: `docs/t2-06-plan` @ `7dd0fbbf`
