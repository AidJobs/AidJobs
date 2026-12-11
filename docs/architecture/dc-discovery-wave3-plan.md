# DC discovery wave 3 — continued discover toward the floor of 100

**Status:** Investigate **Done** 11 December 2026 (read-only). Records PR #483 merged as `8a06e288` at approved head `01ec95d8`. Plan **approved** 11 December 2026. Approval covers recording this decision and the later named W-40 plan for ForGood Inc only. It does not cover Render Live confirmation, production probe, pending, Activate, crawl, Package 4, allowlist code, or iCIMS host expand. No named W-40 has started. ForGood Inc and the Radio Free Asia host expand are not Done.
**Why:** User decision 10 December 2026 — Washington DC maximize, floor **100** Live DC organisations, then keep going. Pack 1 Tier A onboard and Pack 2 BambooHR are done. This wave continues discover and ranks later packs.

**Hard rules (already decided):** honest survey identity for discover; AidJobsBot (`identity="crawler"`, User-Agent AidJobsBot/1.0) for cool-down; robots and refusals fail closed; no UA spoof / challenge solve / IP rotate; company / government / aggregator / school / hospital / name-to-slug gates; one primary source per organisation; do not invent an EIN; **no production probe / pending / Activate / crawl / jobs database write** in this step.

**User decisions this plan needs (only these):**
1. ~~**Approve this plan**~~ — **Done** 11 December 2026. Covers a later named W-40 of the ready Tier A board only, after its own plan approval. Does **not** cover Render Live confirmation, production probe, pending, Activate, crawl, Package 4, allowlist code, or iCIMS host expand. The later plan is `dc-wave3-forgood-w40-plan.md`.
2. **Later separate approvals:** approve `dc-wave3-forgood-w40-plan.md`; named W-40 for ForGood Inc only; Package 4 records after that onboard; Radio Free Asia iCIMS host-expand plan; Brookings host expand stays later and is not started here.

**Recommendation:** the next decision, after this plan is approved, is approval of `dc-wave3-forgood-w40-plan.md` for a later named W-40 of **ForGood Inc** only (`https://apply.workable.com/for-good-daf/`), ranked as the one ready Tier A board. Radio Free Asia stays a later iCIMS host-expand pack. Do not open one giant W-40.

---

## 0. Investigation notes (11 December 2026)

### 0.1 Start state

| Check | Result |
| --- | --- |
| Main folder | `main` at `929cd5c183b28ad497bd227062a2b13e3462ab13` (PR #478). Local changes left untouched: modified `docs/architecture/progress-ledger.md`, untracked `docs/architecture/seo-geo-growth-plan.md` and `docs/architecture/llms-txt-and-jobposting-jsonld-proposal.md`. Not stashed, reset, checked out, restored, committed, staged, or discarded. Not fast-forwarded, because incoming commits include the ledger. |
| `origin/main` at branch start | `66c0cc90b1a038c6116391f1a7c2023cce355b29` (PR #481, Oracle Candidate Experience listing reader). Matched the prompt tip after fetch. |
| `origin/main` during investigate | Moved to `12be37eb33d32889ccf77b758d2eafe8b81bca43` (PR #482). The new commits touch the ledger and organisation-focus records. They are outside the DC Live set used here and do not change the recount of 20. The records commit stays on the wave 3 branch base `66c0cc90`; a merge of `origin/main` was not required before that commit. A later merge of this records PR should keep ledger records already on `origin/main`. |
| Ledger tip text on the branch base | Still named `ec801620` (PR #476). The committed tip is newer than that text. |
| Worktrees left untouched | AidJobsGit-brand-logo, AidJobsGit-composer-credibility, AidJobsGit-employer-demo, AidJobsGit-empty-search, AidJobsGit-jazzhr-plan, AidJobsGit-jazzhr-reader, AidJobsGit-ux-demo. |
| Leftover folders left | Empty AidJobsGit-ashby-p4, AidJobsGit-ashby-reader, AidJobsGit-bamboohr-redwoods; AidJobsGit-seo-island; AidJobsGit-tbt. |
| Archives | `C:\Users\DELL\aidjobs-backups` still has the 10 dumps. Names and sizes only: sources-before-org-type-j1b-20261209-151352.dump 16258; aidjobs-before-unicef-blank-desc-enrich-run-kind-20261205-173431.dump 2965633; jobs-before-workday-apply-url-backfill-20261204-230702.dump 2561053; jobs-before-deadline-shorten-backfill-20261204-193534.dump 2430540; jobs-before-advert-language-backfill-20261204-150348.dump 2395451; jobs-before-remote-modality-backfill-20261203-144943.dump 2139298; jobs-before-code-form-backfill-20261202-025326.dump 1960115; jobs-before-duty-station-backfill-20261201-234811.dump 1679954; jobs-before-city-backfill-20261130-141040.dump 1183471; jobs-before-location-backfill-20261128-232714.dump 1178958. |
| Branch | `data/us-state-dc-discover-wave3` from `origin/main` at `66c0cc90`, worktree `AidJobsGit-dc-wave3`. No temporary clone. |
| Queue | Absent from the fresh worktree. Regenerated locally with `us_state_dc100.py queue`: **4,409** DC eligible-with-finance. Not committed. IRS extracts copied into the worktree gitignored `tools/survey/raw/` so the queue command could run. |

### 0.2 DC Live recount

Artefact: `docs/architecture/source-survey/us-state-dc100-live-recount.csv`. Counted from the ledger, Pack 1 onboard CSV, Pack 2 onboard CSV, the earlier recount rows, organisation-focus names, and later production records on the branch base. No admin sign-in. No production write.

Earlier recount rows keep their meaning. Pack 2 onboarded rows are added. Together for Girls is recorded and not counted.

| Bucket | Orgs | Count |
| --- | --- | --- |
| Pack 1 net-new | CSIS, APHA, NPR, Democracy Forward, Aspira, Partnership for Public Service, ONE Campaign, American Flood Coalition, Reproductive Freedom for All, Global Fishing Watch, Just Vision | **11** |
| Already Live before Pack 1 | World Central Kitchen, C4ADS, Evidence Action kept source `7a4f7997` | **3** |
| BambooHR Wave A, already Live | ICCT `620c845d` tenant `icct`; CIVIC `b13cc73b` tenant `civilians` | **2** |
| Already Live DC HQ | World Resources Institute `6f6fcfe8`, EIN `521257057`. Do not add a second WRI source. | **1** |
| Pack 2 onboarded | Refugees International `195baa20-3dfe-4079-859e-608056689dab`; 350.org `d8755076-0868-430a-a73c-4fd60b8b15c9`; Luminate Foundation `5fb342ca-932e-45e5-bfa3-80ff0df51ee7` | **3** |
| Held, not Live | Together for Girls, probe admitted 0 (`no_qualifying_structured_evidence`). Not re-probed. | **0** |
| **DC Live now** | | **20** |
| Gap to floor 100 | | **80** |

No later merged record on the branch base changed the DC Live set. Taleo Vital Strategies is onboarded and is not a DC scoreboard row. Vital Strategies is not counted here. PR #482 is not a DC scoreboard row and does not change the count of 20.

Nature Conservancy, Winrock, HRW, Clinton Foundation, and Omidyar remain Live and are not DC IRS HQ for this scoreboard.

### 0.3 Discover

Command, unchanged: `python tools/survey/us_state_dc100.py discover --resume --target 250 --limit 80`.

The tool retries earlier discover `no_website` skips. Slice 2 therefore rechecked those organisations. That is existing tool behaviour.

| Slice | Checked | Shortlist before | Shortlist after | New rows | Stop reason |
| --- | --- | --- | --- | --- | --- |
| 1 | 80 | 30 | 36 | **6** | Recorded `--limit 80` |
| 2 | 80 | 36 | 44 | **8** | Recorded `--limit 80`; queue walking then stopped |

Slice 1 added 6 rows, which is 5 or more, so one further slice ran. Queue walking stopped after that second slice. The whole queue was not walked.

After both slices: shortlist **44**, overflow **0**, skips **209**, manifest phase `discover`, checked 80 on the last slice. No early stop for network failures or refusals. The tool cooled hosts after three refusals and continued, which is existing maximise behaviour. `h2 connection driver error: connection reset` appeared and the run continued.

New shortlist rows:

| Org | System | Board URL | Jobs |
| --- | --- | --- | --- |
| MEANS DATABASE INC | own site | `https://hawthornelane.com/jobs/` | 10 |
| AVIV FOUNDATION INC | own site | `https://workfornonprofits.org/jobs/washington-dc-usa` | 71 |
| RADIO FREE ASIA | iCIMS | `https://careers-rfacareers.icims.com/` | 15 |
| UNIDOSUS | own site | `https://www.unionstationdc.com/jobs/` | 2 |
| CENTER FOR AMERICAN PROGRESS | own site | `https://www.americanprogressaction.org/about/jobs/` | 21 |
| PUBLIC WELFARE FOUNDATION INC | own site | `https://workfornonprofits.org/jobs/washington-dc-usa` | 71 |
| FORGOOD INC | Workable | `https://apply.workable.com/for-good-daf/j/5EB1D49100` | 1 |
| BHP FOUNDATION | SuccessFactors | `https://careers.bhp.com/go/All-Jobs/8531900/` | 25 |
| RIGHTS AND RESOURCES INSTITUTE INC | own site | `https://hawthornelane.com/jobs/` | 10 |
| KIND INC | Greenhouse | `https://boards.greenhouse.io/kindsnacks` | 4 |
| ELEANOR CROOK FOUNDATION | own site | `https://workfornonprofits.org/jobs/washington-dc-usa` | 71 |
| AMERICAN JOURNALISM PROJECT INC | labelled Greenhouse | `https://publicaffairsjobs.blogspot.com/` | 92 |
| S & R FOUNDATION | iCIMS | `https://careers-fbmsales.icims.com/jobs/search` | 50 |
| URAC | own site | `https://www.unionstationdc.com/jobs/` | 2 |

### 0.4 Targeted and curated pass

Not run. The first slice added 6 new shortlist rows, so the budget called for one further queue slice and then classification. Wave 2 high-profile checks were not repeated.

### 0.5 Quality classification

`us_state_dc100_quality.py` classified all 44 shortlist rows. Earlier rejects stay rejected: Engine, Celsius, Blockchain, Fernandez, Helvetas USA, IDLO name mismatch, EDF wrong EIN bind, IRI curated bind that landed on REWIRING AMERICA INC.

Automated buckets on the 14 new rows: ForGood Inc `ready_candidate` (`name_in_slug`); the other 13 `name_mismatch`. Each new EIN is bound to the regenerated DC eligible-with-finance queue. No EIN was invented.

Cool-down titles were used to confirm identity where the automated slug gate failed on `www`, an abbreviation, or a wrong search hit.

### 0.6 Cool-down of newly proposed boards

AidJobsBot (`contracts.outbound.fetch_url(..., identity="crawler")`). GET robots, then the listing or public feed only. No job-application pages. No admin probe. No challenge. Raw bodies stay gitignored under `tools/survey/raw/dc-wave3-cooldown/`.

Artefact: `docs/architecture/source-survey/us-state-dc100-discovery-wave3-cooldown.csv`. The same pass recorded classification evidence for the other new rows.

| Org | Robots | HTTP | Jobs | Reader / system | Decision |
| --- | --- | --- | --- | --- | --- |
| ForGood Inc | 200 allowed | 200 | **1** | Workable feed `for-good-daf`; account ForGood, Inc. | **propose later named W-40** |
| Radio Free Asia | 200 allowed | 200 | **15** | iCIMS; title Job Listings at Radio Free Asia | **later iCIMS host-expand** |

### 0.7 Ranked later packs

Artefact: `docs/architecture/source-survey/us-state-dc100-discovery-wave3-candidates.csv`.

**Tier A, later named W-40, ranked by jobs:**

| Org | Store URL | Jobs | Why |
| --- | --- | --- | --- |
| ForGood Inc | `https://apply.workable.com/for-good-daf/` | **1** | Existing Workable reader; jobs greater than 0; robots allowed; EIN bound; not already Live; not a company or mismatch. Store the board URL, not the `/j/` job URL. |

**Later iCIMS host-expand, then a separate named W-40 if jobs still hold:**

| Org | Host | Jobs | Why |
| --- | --- | --- | --- |
| Radio Free Asia | `careers-rfacareers.icims.com` | **15** | Own board confirmed by listing title. Host is outside current `ELIGIBLE_HOSTS` (`careers-cwsglobal.icims.com`, `careers-sos-kd.icims.com`, `careers-nrdc.icims.com`). |
| Brookings Institution | `careers-brookings.icims.com` | **3** on `/jobs/search` at wave 2 | Existing hold. Not expanded here. |

No new BambooHR tenant, JazzHR board, Workday board, Rippling board, Paylocity board, SmartRecruiters board, Cornerstone board, Oracle Candidate Experience board, or Taleo board was proposed from this wave.

### 0.8 Holds

| Org | Reason |
| --- | --- |
| Center for American Progress | Listing title is Center for American Progress Action. Held as entity mismatch. |
| Brookings Institution | iCIMS host not eligible. |
| New America | Later JazzHR pack. California JazzHR leftovers stay deferred. |
| Presidents Alliance | Held until a real DC EIN bind. |
| Results for America | Held until a real DC EIN bind. |
| Together for Girls | Held after probe admitted 0. Not re-probed. |
| ClearPath / All Above All | Rippling later pack. |
| Sabin Vaccine Institute | Paylocity name mismatch. |
| World Resources Institute | Already Live. Workday recheck stays a second-source hold. |

CLEAR Global and ActionAid Wave B stay out. They did not appear as DC boards to rank.

### 0.9 Rejects

New rejects: Means Database Inc and Rights and Resources Institute Inc (Hawthorne Lane listing); Aviv Foundation, Public Welfare Foundation, and Eleanor Crook Foundation (Work for Nonprofits aggregator; Eleanor Crook cool-down returned ConnectError); UnidosUS and URAC (Union Station D.C. jobs); BHP Foundation (BHP company careers); KIND Inc (KIND snacks company board); American Journalism Project Inc (third-party jobs blog); S & R Foundation (Foundation Building Materials LLC).

Earlier rejects kept: Engine, Celsius, Blockchain, Fernandez, Helvetas USA, IDLO name mismatch, EDF wrong EIN bind, IRI / REWIRING AMERICA INC.

### 0.10 Rejected alternatives

| Option | Why reject |
| --- | --- |
| One giant W-40 | Approval hygiene; wave packs stay separate. |
| Stopping maximise because a slice adds 0 | The floor is 100 Live DC organisations, then keep going. This wave did not stop for a barren slice. |
| Inventing an EIN | A board whose EIN is not bound stays held. |
| A second source for an already Live organisation | One primary source per organisation. |
| Widening BambooHR to all tenants | Allowlist stays per tenant, and no new tenant was proposed. |
| Expanding iCIMS hosts inside this investigate | Host expand is a later code plan. |
| Onboarding Brookings, New America, Presidents Alliance, Results for America, or Together for Girls in this step | Each stays held or later. |
| Starting Oracle AGRA or Render Live from this chat | Out of this investigate. |
| Treating aggregator or wrong-entity search hits as Tier A | They are not the organisation's primary source. |

### 0.11 Independent review

Independent review: Request changes. Applied fixes that stay inside this investigate: plan start-state wording, strategy status line and section 9 stale Pack 2 allowlist text, and wave 1 plan status that still said Pack 2 was not Done. The review also asked to merge `origin/main` at `12be37eb` before the records commit. That merge was not required to commit the records, so it was not done. No review request asked for allowlist code, host expand, W-40, or onboard.

### 0.12 Pack 2 records correction

Pack 2 records PR #476 is merged as `ec801620cde1521a61a9d5079f48e090d2975d41` at approved head `5ecc60d6e9295ecb503b21c67b4735a099f3947b`. The wave 2 plan status and strategy section 14.4 previously said the records PR was not merged. Both are corrected in this records pull request.

---

## 1. Later sequence

1. Plan approval for the later named W-40 of ForGood Inc only (`dc-wave3-forgood-w40-plan.md`). Not approved yet. The named W-40 has not started.
2. After that approval, and after any required Render Live confirmation for the reader already on main, named W-40: cool-down re-check, then probe → pending → Activate → first crawl. Store `https://apply.workable.com/for-good-daf/`. `org_type` to confirm at onboard. `source_type` `api`. Hold the board if it would admit 0.
3. Package 4 records after that onboard.
4. Later iCIMS host-expand plan for Radio Free Asia, and separately for Brookings. Do not start either here.
5. Continue DC discover toward and past 100 Live organisations.

---

## 2. Copy-ready approval lines

**Plan approve:** recorded 11 December 2026. The wave 3 plan approval does not approve the ForGood W-40 plan.

**ForGood W-40 plan approve (next user decision):**

> Approve DC wave 3 ForGood Inc named W-40 plan `docs/architecture/dc-wave3-forgood-w40-plan.md`. This covers the later named W-40 of ForGood Inc only (`https://apply.workable.com/for-good-daf/`), after Render Live confirmation and a separate named W-40 approval. It does not cover the production probe, pending, Activate, crawl, Package 4, allowlist code, iCIMS host expand, Brookings, New America, Presidents Alliance, Results for America, Together for Girls, or any other board onboard.

**Named W-40 (later, after the ForGood plan approval and Render Live confirmation):**

> Approve named W-40 for ForGood Inc only — probe → pending → activate → first crawl; then Package 4 records PR.

**iCIMS host expand (later, separate):**

> Approve a later iCIMS host-expand plan for Radio Free Asia only. Do not expand hosts in the wave 3 investigate.

**Merge approve (records PR, later):**

> Approve merge of the DC discover wave 3 records PR at head `<SHA>`.
