# iCIMS host expand — Natural Resources Defense Council (NRDC)

**Status:** **Done** 8 December 2026 (this PR).  
**Why:** CA-100 §13.4 Step 1 approved probe/onboard of Kiva + NRDC. Kiva Greenhouse onboarded Live. NRDC Live probe on `https://careers-nrdc.icims.com/jobs/search` fell through to `general` (26 found / **0 admit**: `needs_job_page` 19, `no_qualifying_family` 6, `root_careers_page` 1) because `IcimsPlainListingReader.ELIGIBLE_HOSTS` was only Church World Service + SOS Children's Villages (PR #261). Without this host on the allowlist, NRDC cannot contribute jobs toward the CA-100 scoreboard (0-insert canary does not count).

**Hard rules (already decided):** honest crawler identity only; robots and refusals fail closed; no UA spoof / challenge solve / IP rotate; GET-only plain iCIMS listing (existing reader); no production probe / Activate / crawl / jobs DB write in the allowlist PR — those stay a separate onboard approve after Render Live.

**User decisions this plan needs (only these):**
1. **Approve this plan** — **Done** 8 December 2026 (covers cool-down capture under AidJobsBot, fixture + host add + tests, independent review and review fixes; not Render Live confirmation beyond naming it, not W-40 onboard).
2. **Merge approval naming the head** of the code PR.
3. **Separate approvals later:** Render Live on the tip; then W-40 NRDC onboard (probe → pending → activate → first crawl) + Package 4 `org_focus` in the onboard records PR. **Done** 8 December 2026 — Render Live on `8fda52dc`; source `2d851ffc-c058-4105-9220-6682c5951ff7`; crawl `e5d436cc-0714-42a0-960e-2b40cdff576b` 23/23; Live sources **88**.

---

## 0. Investigation notes (7–8 December 2026)

| Claim | Evidence |
| --- | --- |
| iCIMS reader bound to two hosts only | `apps/backend/crawler/plugins/icims.py` `ELIGIBLE_HOSTS`; docstring + `test_eligible_hosts_are_only_the_two_known_accounts` |
| CWS/SOS Live path | ledger Production 1 Dec 2026; URLs `…/jobs/search`; reader `icims`; source_type `html` |
| NRDC cool-down listing reachable | WebFetch cool-down GET of `https://careers-nrdc.icims.com/jobs/search` → HTTP 200, **“Search Results Page 1 of 2”**, many `…/jobs/{id}/{slug}/job` cards (CA offices among locations) |
| Live W-40 probe (signed-in admin, after rate-limit cool-down) | `ok: true`, reader **`general`**, suggested `html`, count/expected 26, admitted **0** |
| Admin probe whole-budget | `crawler_v2/probe.py` `PROBE_SECONDS = 20.0` — under load NRDC timed out once before succeeding as `general`; after allowlist, space probes; full multi-page proof is the first crawl, not the probe |
| Kiva half of Step 1 Done | source `6c48cae2-7553-4298-a62f-7d40b7c55713`; crawl `34126487-3d30-45e6-9757-82f1b74c1610` at 16:14:23 UTC; 4/4; Live sources **87** (86 active, Oxfam GB paused) |
| NRDC is a CA-stream prospect, not CA-EIN | Excel / §13.3 do-now ATS (CA offices on the board); P0b match row is NY EIN — still in the approved CA-100 fill path |

**Rejected alternatives**

| Option | Why reject |
| --- | --- |
| Onboard NRDC as `general` html canary (TPL-style 0-insert) | CA scoreboard requires first crawl that **stores jobs**; wastes a Live row |
| Widen to all `*.icims.com` in one PR | Original reader decision: per-host fixtures; keep that discipline |
| Force `parser_hint` without host gate change | Gate is in `eligible_listing_url`; hint cannot bypass |

---

## 1. Build sequence (one code PR after plan approve)

**Base tip:** rebase/create from current `origin/main` at build start (after the Kiva records PR merges if that lands first).

1. **Cool-down capture (ops, under AidJobsBot + care@aidjobs.co):** **Done** 8 December 2026.
   - `https://careers-nrdc.icims.com/robots.txt` first; AidJobsBot allowed `/jobs/search` (not a blanket `/jobs` refuse).
   - One GET of `https://careers-nrdc.icims.com/jobs/search` (page 1) → HTTP 200, Page 1 of 2, 20 cards.
   - One GET of `https://careers-nrdc.icims.com/jobs/search?pr=1` (page 2) → HTTP 200, Page 2 of 2, 3 cards.
   - Fixtures `apps/backend/tests/fixtures/icims/nrdc.html` and `nrdc-page2.html`. Gitignored raw under `raw-html/icims-nrdc-cooldown-2026-12-08/`.
2. **Code:** **Done** in this PR.
   - Added `careers-nrdc.icims.com` to `ELIGIBLE_HOSTS` (three known hosts).
   - Path rule `/jobs/search` unchanged.
   - Walk follows real next pages via `pr=` (page cap 30); last-page detection uses page_of / current `pr` so prior-page links are not treated as next.
   - Card label **Job Locations** (NRDC) read alongside Location / Additional Locations (CWS/SOS).
3. **Tests:** **Done** in `test_icims.py` — three-host set; NRDC page-1/page-2 verbatim rows; two-page walk (spy fetches only next listing URL); admission of 23 cards; CHAI / other hosts still ineligible; CWS/SOS regressions kept.
4. **Docs in same PR:** ledger Done line for the expand (no onboard); this plan Status → Done; strategy §13.4/§13.5 pointer that host expand is Live-ready pending Render + onboard approve.
5. **Out of this PR:** production probe, Activate, crawl, Package 4 for NRDC, any other iCIMS tenant.

---

## 2. After merge

1. User confirms **Render Live** on the tip.
2. Separate approve: W-40 NRDC onboard only (`https://careers-nrdc.icims.com/jobs/search`, `org_type` ingo, `source_type` html) → Package 4 + records. Space the admin probe (prior 429/503 the same day as Kiva).
3. Then resume §13.4 HTML openers (Asia Foundation, IIBA, ReSurge, Heal the Bay, …).

---

## 3. Safeguards

- No production write in the allowlist PR.
- Do not onboard from `general` fall-through.
- Do not expand hosts beyond NRDC in this PR without a new plan.
- Capture both listing pages before coding completeness assertions.
- Rate-limit: space admin probes; one host at a time after prior 429/503 incidents on 7 December 2026.
