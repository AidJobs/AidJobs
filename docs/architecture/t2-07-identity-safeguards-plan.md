# T2-07 — Identity safeguards (D-8): count de-dupe, daily-mail rate, add-source warn

**Date:** 18 December 2026  
**Scope:** Investigate + plan only. **No build in this chat.** No crawl, reindex, EIN match, or production DB writes.  
**Live tip at investigate:** `7dd0fbbf` (PR #574 T7-01b).  
**Debt row:** `technical-debt-plan.md` T2-07 / decision **D-8**.  
**Hard boundary:** keep today's job identity (`contracts/identity.py` stays; no second key, no algorithm rewrite). Three safeguards only, plus pin/refuse-on-mismatch for the **count** formula (and a heuristics-flag pin that does not rewrite keys).

---

## 0. Decision reminder (already made)

**D-8 (section 1.4 + Addendum M, 15 December 2026):** keep title + cleaned apply-link identity. Measured open duplicate rate **1.3%** (24 groups, 29 extra of 2,298 open), **none across sources**. Add:

1. The **3,000-gate count** drops same organisation + title + place duplicates (D-3: one count per real job).
2. **Duplicate rate per source** in the daily mail; **alert above 3%**.
3. **Add-source flow warns** when the organisation already has a source; the **count** removes cross-source duplicates when both boards are crawled.

Revisit a second key (employer id) only if the rate passes 3% or cross-source duplicates appear. `duplicate_of` stays unused (empty everywhere at measure).

---

## 1. Current state (investigate findings)

### 1.1 Identity (out of build scope — cite only)

| Piece | Where | Today |
|---|---|---|
| Dispatch | `apps/backend/contracts/identity.py:1–48` | Algorithms A/B; `write_key` / `both_keys`; env `EXTRACTION_GLOBAL_HEURISTICS` (default true) |
| Contract | `aidjobs-migration-contract.md` §7–8 | No new algorithm without a separate decision; match on either historical key; do not replace stored keys |
| Writer | `contracts/upsert.py`, `contracts/persist.py` | Call `both_keys` / `write_key` |
| Crawler flag read | `crawler_v2/simple_crawler.py:475` | Sets `use_global_heuristics` from the same env |

**T2-07 does not change these files.** Safeguards sit beside identity, not inside it.

**Update, 29 December 2026 (close-out X-8, #650 `101deb9d`):** `EXTRACTION_GLOBAL_HEURISTICS` is now a constant `True` in `contracts/identity.py`; the environment setting is no longer read. `simple_crawler.py` sets `use_global_heuristics` from that constant, so new keys use algorithm B and both algorithms stay for matching. The soft pin in `contracts/duplicate_metrics.py` compares the constant. The contract section 7 wording can be aligned in a later contract amendment (not part of the 31 December 2026 amendment).

### 1.2 Addendum M measurement (no committed script)

Addendum M (`technical-debt-plan.md` ~622–633) was a **read-only** count session: open jobs grouped by organisation + title + location with different URLs. **No reusable script** was left in `apps/backend/scripts/` for that query. Closest cousins:

- `scripts/measure_us_nonprofit_share.py` — open cohort size via `open_jobs_sql` + `is_us_domestic_nonprofit` (row count, **no** org/title/place de-dupe).
- `app/data_quality.py` (`check_duplicate_urls` ~133–167, DB duplicate URLs ~313+) — **URL** duplicates in a batch / admin quality, not org+title+place and not daily mail.

Fixtures for T2-07 must **encode** the Addendum M definitions so the count and mail rate cannot drift from that decision.

### 1.3 What “the 3,000 count” is today

| Surface | Path | De-dupe? |
|---|---|---|
| Cohort predicate | `contracts/us_nonprofit_cohort.py:10–36` | Membership only (US + EIN + not UN) |
| Hub / landings | `app/landings.py` `hub_membership` ~308+, `build_catalog_from_jobs` ~384+ | Each open job increments `count` once; **no** org+title+place collapse |
| Measure script | `scripts/measure_us_nonprofit_share.py` | `len(cohort)` of open rows |
| Public open_count | search / discovery facets | Open-row based; not the beta gate helper |

There is **no** shared “count toward 3,000” helper that collapses same org + title + place. That is the first safeguard gap.

**Place field (recommend):** use normalised `location_raw` (trim + casefold), matching Addendum M’s “location” wording. Do **not** use city alone (empties would false-merge) or drop place (Addendum M treated different places as **not** duplicates: 111 groups). Remote / blank location: empty place string after normalise still participates in the key (two blank-place rows with same org+title collapse).

**Org key (recommend):** prefer `organisation_id` when Gate 8 columns are ready (`contracts/organisations.py:20–58`, `lookup_organisation_id` ~193+); else trimmed `org_name` (same trim rule as organisations). Cross-source collapse uses the same org key so two sources for one employer count once per title+place.

### 1.4 Daily mail path (shared with T2-06)

| Step | Where |
|---|---|
| Scheduler | `orchestrator.py` `_crawl_health_once` ~1798–1805 → `run_crawl_health_once(..., d7_counts=...)` |
| Compose + send | `apps/backend/app/crawl_health.py` — `classify_sources` ~44, `compose_message` ~111–143, `run_crawl_health_once` ~242–278 |
| D-7 appendix | `contracts/d7.py` `day_counts` ~284, `format_d7_mail_lines` ~305–332; injected as `d7_lines` into `compose_message` |

Today’s body sections: Failed / Partial / Refused / Overdue / Half-matched, then optional D-7 lines. **No duplicate-rate section.**

**Collision with Agent C (T2-06):** T2-06 adds empty / sharp-drop / pause lines into the **same** mail module.  
**Agent B (this plan) claims the duplicate section** of that mail:

- **Shared mail module path:** `apps/backend/app/crawl_health.py`  
- **B owns:** optional `duplicate_lines` (or equivalent) passed into `compose_message`, and the call site in `run_crawl_health_once` that loads duplicate metrics.  
- **C owns:** empty / drop / pause classification and those section lines in the same `compose_message` / `classify_sources` area.  
- **Coordination rule:** B’s PR may add a clearly named hook (`duplicate_lines: Optional[List[str]] = None` after `d7_lines`, append after D-7). C must not rewrite that hook; C adds its own sections without renaming B’s parameter. If both land the same week, rebase so both parameters coexist.

Duplicate **metrics** logic lives outside the mail composer (see §2.2) so C never needs to edit the rate SQL.

### 1.5 Add-source warn surface

| Layer | Where | Today |
|---|---|---|
| API create | `app/sources.py` `create_source` ~306–455 | 409 only for **same `careers_url`**; links `organisation_id` via `lookup_organisation_id` when columns ready; **no** “org already has another source” check |
| API import | same file `import_source` ~992+ | Same pattern |
| Org list | `list_organisations` ~238 | Admin helper; unused by add modal for warn |
| UI | `apps/frontend/app/admin/sources/page.tsx` `handleAddSource` ~492–555 | POST `/api/admin/sources`; success toast; errors only — **no** second-source warning |

Warn is soft (allow create); not a 409 block.

---

## 2. Recommended design

### 2.1 Count de-dupe helper (fixtures first)

**New module (recommended path):** `apps/backend/contracts/count_dedupe.py`

Responsibilities:

1. `place_key(location_raw) -> str` — trim + casefold (document empties).
2. `org_key(organisation_id, org_name) -> str` — prefer non-null org id string; else trimmed name.
3. `count_key(org_key, title, place_key) -> tuple` — title trim + casefold.
4. `dedupe_open_jobs(rows) -> list` / `deduped_count(rows) -> int` — keep one row per key (stable: prefer earliest `id` or `first_seen_at` / `last_seen_at` — **pin in fixtures**).
5. `COUNT_DEDUPE_ALGORITHM_ID = "d8-org-title-place-v1"` — string constant; tests and callers assert equality; **refuse** (raise / return error) if a caller passes a different id (pin / mismatch).

**Call sites for the 3,000 gate (build PR, in order):**

1. Pure helper + unit fixtures (no DB).
2. Wire into `scripts/measure_us_nonprofit_share.py` (or a sibling `measure_us_nonprofit_count.py`) so N for the gate is **deduped** cohort size. Print both raw and deduped for honesty.
3. Optional later (same PR if small): a single function used by any admin/beta progress readout — **not** required to change public hub card counts in the first build (hub UX change is visible; recommend gate/measure first, hub follow-up only if owner wants public N to match the gate).

**Cross-source:** same helper ignores `source_id` in the key. When two sources share an org, identical title+place collapse. Matches D-8 safeguard (3) for the count.

**Inside-source:** same key collapses the Addendum M case (different apply URLs).

### 2.2 Per-source duplicate rate + daily mail alert

**New module (recommended):** `apps/backend/contracts/duplicate_metrics.py`

- Input: open jobs with `source_id`, org, title, place (and optionally apply_url for diagnostics).
- Per source: `open_n`, `extra_rows` where extra = open_n − unique(org,title,place) **within that source** (rate definition matches Addendum M “inside one source”).
- `rate = extra_rows / open_n` (0 if open_n == 0).
- `DUPLICATE_ALERT_THRESHOLD = 0.03`.
- `format_duplicate_mail_lines(stats) -> list[str]`: always emit a short “Duplicate rate (org+title+place, open):” block; list sources **at or above 3%** with rate and counts; if none, `(none above 3%)` so silence is not ambiguous (same style as crawl_health empty categories).

**Wire:** `run_crawl_health_once` loads metrics (one SQL or reuse rows already needed — prefer one focused query in the metrics module, read-only SELECT), formats lines, passes to `compose_message(..., duplicate_lines=...)`.

**Do not** pause sources from this rate in T2-07 (T2-06 owns pause/empty behaviour).

### 2.3 Add-source warning

**API (`create_source` / `import_source`):** before insert, if Gate 8 ready and `organisation_id` resolves (or name matches), `SELECT` other non-deleted sources for that org. If any exist, still create, but response includes e.g. `warning: "This organisation already has N source(s): …"` and/or `data.existing_sources: [...]`. Same URL remains 409.

**Fallback without org id:** match trimmed `org_name` against other non-deleted sources (same trim as organisations).

**UI:** on success, if `warning` / `existing_sources` present, `toast.info` (or non-blocking banner in the add modal) **in addition to** success — do not block Activate. Optional: probe-time check when org name is filled (nice-to-have; not required for v1).

### 2.4 Pin / refuse on mismatch (without rewriting identity)

Two pins, both **outside** `identity.py`:

| Pin | What | On mismatch |
|---|---|---|
| Count algorithm id | `COUNT_DEDUPE_ALGORITHM_ID` must equal `"d8-org-title-place-v1"` at call sites / mail / measure | Raise / refuse the count or mail appendix (fail closed in tests; measure script exit non-zero) |
| Heuristics flag pin (optional but recommended in same PR) | Document expected production `EXTRACTION_GLOBAL_HEURISTICS=true` (today’s default). Startup or crawl-health self-check compares env to pinned expected | Log + include one mail line “Identity heuristics flag mismatch”; **do not** rewrite hashes. Hard refuse of the whole crawler only if owner wants that later — **recommend soft mail line first** to avoid outage from a mis-set env |

Changing either algorithm A/B or adding a third key remains a **separate** approved decision (contract §7).

---

## 3. Fixtures-first build order

1. **Fixtures / unit tests for `count_dedupe`** — cases: same org+title+place different URLs → count 1; different place → 2; cross-source same org → 1; blank place; case/whitespace; algorithm id mismatch refuses.
2. **Fixtures for `duplicate_metrics`** — source A at 1%, source B at 5% → only B in alert list; empty open → no divide-by-zero; format lines stable.
3. **Mail compose unit** — extend `tests/test_crawl_health.py` / `test_d7_unit.py` pattern: `compose_message` with `duplicate_lines` appends after D-7; empty alert list still shows the section header.
4. **Add-source API unit** — create second source for same org → 200 + warning payload; duplicate URL still 409; no warning when first source for org.
5. **Frontend test** — success path shows warning toast when API returns warning (mock fetch).
6. **Wire measure script** — print raw vs deduped (read-only; no production run required to merge).
7. **Independent review** (debt plan: orchestration/persistence/expiry-class changes get isolated review — T2-07 is listed with T2-02 for review habit; treat count + mail as review-worthy even though identity is untouched).

No production crawl, reindex, or DB write in the build chat unless the owner separately asks for a read-only measure after merge.

---

## 4. PR boundaries

| PR | Contents | Avoid |
|---|---|---|
| **This docs PR** | `docs/architecture/t2-07-identity-safeguards-plan.md` only | debt-register, T7-03, T2-06 plan, ledger tip |
| **Build PR 1 (recommended)** | `contracts/count_dedupe.py`, `contracts/duplicate_metrics.py`, crawl_health hook + tests, sources warn + UI toast, measure script print | `contracts/identity.py`, upsert/persist identity paths, T2-06 empty/pause classifiers |
| **Build PR 2 (optional)** | Public hub/landings count uses dedupe so displayed N matches the gate | Only if owner wants visible hub parity |

**Branch (build, when approved):** `td/t2-07-identity-safeguards` from up-to-date `origin/main`.

**Shared mail file claim for Agent C:** `apps/backend/app/crawl_health.py` — B adds `duplicate_lines` to `compose_message` / `run_crawl_health_once`; C adds empty/drop/pause sections without replacing that parameter.

---

## 5. Risks

| Risk | Mitigation |
|---|---|
| Collapsing remote jobs that share blank place but are different roles | Title is in the key; only identical titles collapse |
| Org name spelling variants look like two orgs | Prefer `organisation_id`; warn path uses same lookup as create |
| Mail PR fights T2-06 | Named `duplicate_lines` hook; metrics module separate; rebase rule in §1.4 |
| Soft heuristics pin ignored | Start with mail line; escalate to hard refuse only with owner approval |
| Hub N drops vs marketing copy | First PR: gate/measure only; hub change optional PR 2 |
| Touching identity “while here” | Explicit forbid list: identity.py, upsert key write, persist heal of keys |

---

## 6. Out of scope

- Rewriting or versioning `contracts/identity.py` / choosing algorithm A vs B as sole winner.
- Filling or using `duplicate_of`.
- Pausing sources for high duplicate rate (T2-06).
- Employer-id second key (revisit trigger only).
- Production measure / tunnel / crawl / reindex / EIN writes.

---

## 7. Owner approval

Exact phrase to approve **this plan** (investigate + design; authorises a follow-on build chat for Build PR 1 as in §4, still with the usual merge approval naming the head):

**Approve build T2-07 (D-8 identity safeguards: count de-dupe, mail duplicate rate, add-source warn; fixtures first; identity.py unchanged)**

Does **not** approve: merge of a build PR, production crawl/reindex/EIN/DB writes, identity algorithm change, or hub count UX change (PR 2).
