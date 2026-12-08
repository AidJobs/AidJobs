# BambooHR CA allowlist expand (Human Appeal cohort)

**Status:** Done (code; cool-down verified 8 December 2026). Awaiting merge → Render Live → W-40 onboard (separate approves).  
**Why:** CA-100 §13.4 step 4 unlocks BambooHR supply. The GET-only `BambooHRFeedReader` already exists ([PR #334](https://github.com/AidJobs/AidJobs/pull/334); Wave A Live). It is gated by `ELIGIBLE_TENANTS` = `{eastwestcenter, civilians, icct}` only. Six California-stream boards with open jobs are held solely because their tenants are outside that set. Expanding the allowlist (with cool-down fixtures + tests) unblocks W-40 onboard toward the CA scoreboard; **no new reader**.

**Hard rules (already decided):** honest crawler identity only; robots and refusals fail closed; no UA spoof / challenge solve / IP rotate; GET-only `/careers` → `/careers/list` JSON (existing reader); store careers URL as `https://{tenant}.bamboohr.com/careers` (never `/careers/{id}` or `/careers/list`); no production probe / Activate / crawl / jobs DB write in the allowlist code PR — those stay a separate onboard approve after Render Live.

**User decisions this plan needs (only these):**
1. **Approve this plan** — covers Phase 0 cool-down under AidJobsBot for the six tenants below, fixture + allowlist + tests, independent review and review fixes; not Render Live confirmation beyond naming it; not W-40 onboard.
2. **Merge approval naming the head** of the code PR.
3. **Separate approvals later:** Render Live on the tip; then W-40 for the six (probe → pending → activate → first crawl) + Package 4 in the onboard records PR.

**Recommendation (locked in this plan):** do the **six-tenant CA expand** in one code PR; hold zero-job boards and original Wave B (CLEAR Global / ActionAid) for later; do **not** build a second BambooHR reader.

---

## 0. Investigation notes (8 December 2026)

### 0.1 Existing reader (no rebuild)

| Claim | Evidence |
| --- | --- |
| Reader Live | ledger Production 4 Dec 2026 Wave A; sources `d132ba58` / `b13cc73b` / `620c845d`; reader name `bamboohr-feed` |
| Gate | `apps/backend/crawler/plugins/bamboohr.py` `ELIGIBLE_TENANTS`; docstring: expanding needs its own confirmed cool-down |
| Path rule | `eligible_careers_url`: exactly `/careers` (not `/careers/{id}`, not `/careers/list`) |
| Completeness | `meta.totalCount` + full `result` array; no pagination |
| Tests | `apps/backend/tests/test_bamboohr.py` asserts Wave A set only — must update when expanding |
| Original Wave B (held) | CLEAR Global `clear`, ActionAid `actionaidinternational` — **not** this CA plan (`bamboohr-reader-plan.md` §5 P4) |

### 0.2 Candidate inventory (CA stream)

Sources: Excel `later_bamboohr_allowlist`, CA-100 shortlist / quality-classify / Batch 2 `hold_allowlist`, CA skips (zero_jobs).

**In scope for this expand (jobs live today — read-only WebFetch of `/careers/list`, 8 Dec 2026):**

| Org | Tenant | Store URL | `totalCount` today | Notes |
| --- | --- | --- | --- | --- |
| Human Appeal Inc. / Human Appeal USA | `humanappeal` | `https://humanappeal.bamboohr.com/careers` | **41** | Shortlist deep-link `/careers/30` must **not** be stored; Excel duplicate Human Appeal / Human Appeal USA → one source. Board is multi-country (UK/CA/US/PK); still the approved CA-stream board. |
| Global Fund for Women | `globalfundforwomen` | `https://globalfundforwomen.bamboohr.com/careers` | **2** | Not `/careers/146`. |
| Edify | `edifyorg` | `https://edifyorg.bamboohr.com/careers` | **8** | Excel said ~4; live count higher. Tenant slug is `edifyorg`, not `edify`. |
| Youth Development Labs (YLabs) | `ylabs` | `https://ylabs.bamboohr.com/careers` | **2** | Shortlist root URL; store `/careers`. |
| Textile Exchange | `textileexchange` | `https://textileexchange.bamboohr.com/careers` | **1** | |
| Global Energy Monitor | `globalenergymonitor` | `https://globalenergymonitor.bamboohr.com/careers` | **2** | Includes a “General Interest Application” row — still a feed opening; admit like any other. |

Expected volume if all six onboard cleanly: **~56** jobs (live counts; will drift).

**Out of this allowlist PR / this onboard wave:**

| Org / item | Why |
| --- | --- |
| Maisha Meds `maishameds` | `/careers/list` **totalCount 0** today (same as CA-100 skip). Recheck later; do not add to allowlist until jobs > 0 (or add only after a cool-down that proves openings — **recommend leave out** of this PR to keep fixtures honest). |
| Thousand Currents `thousandcurrents` | **totalCount 0** today. Same hold. |
| IDinsight `idinsight` | **totalCount 0** today; also original reader-plan Wave B / sign-in history. Hold. |
| Valhalla Foundation | Shortlist mis-tagged BambooHR; URL is own-site `valhalla.org/careers/` — **html path**, not this PR. |
| CLEAR Global / ActionAid | Original Wave B; not CA Excel/shortlist primary for this step. Separate plan later. |
| Evidence Action / WaterAid America / World Vision BambooHR | Dual-primary / ambiguous rejects already in `bamboohr-reader-plan.md` — unchanged. |
| Widening to all `*.bamboohr.com` | Rejected: keep per-tenant fixtures + cool-down discipline (same as iCIMS / Jobvite). |

### 0.3 Shape / label checks (no code change expected)

Live JSON envelopes match Wave A: `{ meta: { totalCount }, result: [ … ] }` with `jobOpeningName`, `id`, location objects. Employment labels seen (`Full-Time`, `Full-Time - Fixed Term Contract`, `Casual - Fixed Term Contract`, `Temporary - Casual Worker`, `Part-Time …`, `Contractor`, `Full Time (IC)`) are covered by existing `_EMPLOYMENT_HINT` or safely dropped if non-matching — **no employment-parser change in this PR** unless cool-down fixtures prove a new failure mode (then stop and ask).

### 0.4 Rejected alternatives

| Option | Why reject |
| --- | --- |
| New BambooHR reader | Already Live; waste |
| Onboard without allowlist via `general` html | SPA shell → 0 admit / canary; wastes Live rows |
| Allowlist-only PR without AidJobsBot cool-down fixtures | Violates reader plan: expand needs confirmed cool-down + fixtures |
| Include zero-job tenants “for later” in the same allowlist | Fixtures would be empty; prefer re-open when `totalCount` > 0 |
| Store deep job URLs (`/careers/30`) | `eligible_careers_url` requires bare `/careers`; probe would fail |

---

## 1. Build sequence (one code PR after plan approve)

**Base tip:** current `origin/main` at build start (`b595be85` or later).

### 1.1 Phase 0 cool-down (ops, under AidJobsBot — in the approved plan, before or as first commits)

For **each** of the six tenants, in series (≥5 s between hosts; stop the whole Phase 0 if a host challenges twice):

1. `GET https://{tenant}.bamboohr.com/robots.txt` — AidJobsBot must be allowed for `/careers` and `/careers/list` (Wave A pattern: typically empty `Disallow`).
2. `GET https://{tenant}.bamboohr.com/careers/list` with JSON Accept — expect HTTP 200 and the `meta`/`result` envelope; record `totalCount`.
3. Optional: one GET of `/careers` HTML shell (not required for fixtures).
4. Save verbatim JSON under gitignored `raw-html/bamboohr-ca-cooldown-YYYY-MM-DD/`.
5. Copy fixtures into `apps/backend/tests/fixtures/bamboohr/{tenant}-careers-list.json`.

If any tenant refuses robots, challenges, or returns a non-envelope body: **drop that tenant from this PR** (document in the PR / CSV); do not widen the parser to chase a new shape.

### 1.2 Code

1. Expand `ELIGIBLE_TENANTS` to the six new tenants **plus** the three Wave A (nine total):  
   `eastwestcenter`, `civilians`, `icct`, `humanappeal`, `globalfundforwomen`, `edifyorg`, `ylabs`, `textileexchange`, `globalenergymonitor`.
2. Update docstring (Wave A + CA expand; still not all BambooHR).
3. **No** change to path rules, `careers_list_url`, admission, host-group budget (still none for BambooHR unless 429s appear later).
4. Tests in `test_bamboohr.py` (and any ATS registration cases):
   - `ELIGIBLE_TENANTS` equals the nine-tenant set.
   - Each new tenant: `eligible_careers_url` true for `/careers`; false for `/careers/{id}`, `/careers/list`, bare host.
   - Fixture parse: row count matches fixture `totalCount` / `result` length; sample titles + apply URLs; completeness stop.
   - Non-allowlisted tenant (e.g. `clear`) still ineligible.
   - Wave A regressions kept.
5. Docs in same PR: this plan Status → **Done**; ledger pointer (code only, no onboard); strategy §13.4 note that CA BambooHR awaits Render + onboard; optional survey CSV listing the six tenants + cool-down counts.

### 1.3 Out of this PR

- Production probe / Activate / crawl / Package 4 for any new BambooHR source.
- Original Wave B (CLEAR / ActionAid).
- Zero-job rechecks (Maisha Meds, Thousand Currents, IDinsight).
- Valhalla html.
- Host-group budget for BambooHR.
- Employment-label parser redesign.

---

## 2. After merge (separate approves — full W-40 checklist)

1. User confirms **Render Live** on the crawler tip that includes the nine-tenant allowlist.
2. User approves **W-40 for these six only** (signed-in admin), one-by-one or batched with probe spacing:
   - Probe each `https://{tenant}.bamboohr.com/careers` → expect `api` / `bamboohr-feed`, admit ≈ live count.
   - Pending → Activate → first crawl.
   - Hold any board that admits 0 (do not force canaries unless user says activate anyway).
3. Capture source/crawl ids, fill rates, Live source count.
4. Package 4 `org_focus` for every new `source_id` + `EXPECTED_LIVE_SOURCE_IDS` lock + ledger/strategy/CSV records PR.
5. Sign out after merge of records.
6. **Then** (later plans): zero-job BambooHR recheck; CLEAR/ActionAid Wave B; Jobvite Earthjustice; continued CA discovery.

**Recommended onboard table (after Live):**

| Organisation | `careers_url` | `org_type` | `source_type` |
| --- | --- | --- | --- |
| Human Appeal | `https://humanappeal.bamboohr.com/careers` | `ingo` | `api` |
| Global Fund for Women | `https://globalfundforwomen.bamboohr.com/careers` | `ingo` | `api` |
| Edify | `https://edifyorg.bamboohr.com/careers` | `ingo` | `api` |
| YLabs (Youth Development Labs) | `https://ylabs.bamboohr.com/careers` | `ingo` | `api` |
| Textile Exchange | `https://textileexchange.bamboohr.com/careers` | `ingo` | `api` |
| Global Energy Monitor | `https://globalenergymonitor.bamboohr.com/careers` | `ingo` | `api` |

---

## 3. Safeguards

- AidJobsBot only for cool-down; fail closed on refuse/challenge.
- Per-tenant fixtures; do not claim “all BambooHR”.
- Never store deep `/careers/{id}` URLs from shortlist rows.
- One Human Appeal Live source only (Excel duplicate collapsed).
- No dual-primary exceptions from the original BambooHR plan.
- Independent review of the allowlist + fixture PR (reader surface already reviewed in #334; this PR is gate + fixtures).
- Code PR must not write production DB / crawl.

---

## 4. Success criteria

| Gate | Pass |
| --- | --- |
| Cool-down | Six tenants: robots allow; `/careers/list` envelope; fixtures committed |
| Tests | Nine-tenant allowlist; new fixtures parse; Wave A + non-allowlisted regressions |
| After Render + W-40 | Each onboarded board: `bamboohr-feed`, first crawl stores jobs when `totalCount` > 0; Package 4 complete |
| CA scoreboard | Only boards that **store jobs** count toward CA Live |

---

## 5. Ledger / strategy pointers (in the code PR)

- Last verified: BambooHR CA allowlist **Building** / **Done** (code only).
- Next after merge: Render Live → W-40 six → records.
- Strategy §13.4 item 4: allowlist expand Done in code; onboard separate.
