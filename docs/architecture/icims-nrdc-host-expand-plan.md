# iCIMS host expand — Natural Resources Defense Council (NRDC)

**Status:** plan **approved** 8 December 2026 (user). Not built.  
**Why:** CA-100 §13.4 Step 1 approved probe/onboard of Kiva + NRDC. Kiva Greenhouse onboarded Live. NRDC Live probe on `https://careers-nrdc.icims.com/jobs/search` fell through to `general` (26 found / **0 admit**: `needs_job_page` 19, `no_qualifying_family` 6, `root_careers_page` 1) because `IcimsPlainListingReader.ELIGIBLE_HOSTS` is still only Church World Service + SOS Children's Villages (PR #261). Without this host on the allowlist, NRDC cannot contribute jobs toward the CA-100 scoreboard (0-insert canary does not count).

**Hard rules (already decided):** honest crawler identity only; robots and refusals fail closed; no UA spoof / challenge solve / IP rotate; GET-only plain iCIMS listing (existing reader); no production probe / Activate / crawl / jobs DB write in the allowlist PR — those stay a separate onboard approve after Render Live.

**User decisions this plan needs (only these):**
1. **Approve this plan** — **Done** 8 December 2026 (covers cool-down capture under AidJobsBot, fixture + host add + tests, independent review and review fixes; not Render Live confirmation beyond naming it, not W-40 onboard).
2. **Merge approval naming the head** of the code PR.
3. **Separate approvals later:** Render Live on the tip; then W-40 NRDC onboard (probe → pending → activate → first crawl) + Package 4 `org_focus` in the onboard records PR.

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

1. **Cool-down capture (ops, under AidJobsBot + care@aidjobs.co):**
   - `https://careers-nrdc.icims.com/robots.txt` first; fail closed on refuse / challenge / unreachable.
   - One GET of `https://careers-nrdc.icims.com/jobs/search` (page 1).
   - Because cool-down already showed **Page 1 of 2**, also one GET of the real next page (`pr=1` or the next control the page exposes — not the sort control’s `pr=0`). Fail closed the same way.
   - Save verbatim HTML as fixtures `apps/backend/tests/fixtures/icims/nrdc.html` and `nrdc-page2.html` (same class as `cwsglobal.html` / `sos-kd.html`). Optional gitignored raw copy under `raw-html/` if size warrants.
2. **Code:** add `careers-nrdc.icims.com` to `ELIGIBLE_HOSTS`; update module docstring (“three known hosts”); keep path rule `/jobs/search` unchanged. No reader behaviour change beyond the host gate.
3. **Tests:** extend `test_icims.py`:
   - Rename/replace `test_eligible_hosts_are_only_the_two_known_accounts` for the three-host set; CHAI / other iCIMS still ineligible.
   - Verbatim NRDC page-1 parse: counts, sample titles+URLs+locations, `page_of == (1, 2)`, `has_next` true when next is real.
   - Walk with page-1 + page-2 fixtures: complete when both pages read; spy fetch must request only the next listing URL (no job pages).
   - Admission on listing cards from the walk; fall-through still for non-allowlisted iCIMS.
4. **Docs in same PR:** short ledger Done line for the expand (no onboard); this plan Status → Done; strategy §13.4/§13.5 pointer that host expand is Live-ready pending Render + onboard approve.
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
