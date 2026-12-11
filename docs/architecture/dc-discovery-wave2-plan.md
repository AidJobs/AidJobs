# DC discovery wave 2 — Pack 2 BambooHR allowlist + continued discover

**Status:** Investigate **Done** 10 December 2026 (read-only). Plan **approved** 10 December 2026 for Pack 2 BambooHR allowlist build of `refugeesinternational`, `350`, `togetherforgirls`, and `luminate` only, plus fixtures, tests, independent review, and review fixes. Allowlist merged as `28b975c5` (PR #474). Render Live confirmed on `28b975c`. Named W-40 **Done**: Refugees International, 350.org, and Luminate Foundation onboarded; Together for Girls held after probe admitted 0. Package 4 records written; records PR #476 merged as `ec801620cde1521a61a9d5079f48e090d2975d41` at approved head `5ecc60d6e9295ecb503b21c67b4735a099f3947b`. ICCT/CIVIC re-allowlist, Presidents Alliance, Brookings, and New America stay out.  
**Why:** User decision 10 December 2026 — Washington DC maximize (floor **100** Live DC orgs, then keep going). Pack 1 Tier A onboard is Done (PR #465). Pack 2 unlocks remaining DC BambooHR boards that passed cool-down. Continued discover walked the next IRS slice and a targeted/curated pass because the first bound pass added little.

**Hard rules (already decided):** honest AidJobsBot identity only; robots and refusals fail closed; no UA spoof / challenge solve / IP rotate; company/gov/aggregator/school/hospital/name↔slug gates; one primary source per org; store BambooHR as `https://{tenant}.bamboohr.com/careers` only (never `/careers/{id}` or `/careers/list`); Package 4 `org_focus` on every new source after onboard; **no production probe / pending / Activate / crawl / jobs DB write** until a separate named W-40 approve. Prefer existing readers. Do **not** build a second BambooHR reader. Do **not** widen to all `*.bamboohr.com`. Do **not** open one giant W-40.

**User decisions this plan needs (only these):**
1. **Approve this plan** — covers later Pack 2 allowlist build + fixtures + tests mirroring CA, independent review, and review fixes. Does **not** cover Render Live. Does **not** cover W-40.
2. **Merge approval naming the allowlist PR head** (later, after the code PR exists).
3. **Separate later approvals:** Render Live confirmation; named W-40 for Pack 2 boards; named W-40 for any later Tier A / host-expand boards; Package 4 records.

**Recommendation (locked in this plan):** allowlist **only** tenants that passed cool-down with jobs > 0: `refugeesinternational`, `350`, `togetherforgirls`, `luminate`. ICCT (`icct`) and CIVIC (`civilians`) stay out of the new allowlist pack (already Live; recheck only). Zero-job tenants stay out. Presidents Alliance stays out until a real DC EIN bind exists. No second BambooHR reader. No all-tenant widen. CLEAR Global / ActionAid Wave B stay out unless they appear as DC boards and are explicitly ranked later. Brookings jobs returned, but the host is outside the iCIMS allowlist — later host-expand pack, not Pack 2. New America stays a later JazzHR pack.

---

## 0. Investigation notes (10 December 2026)

### 0.1 Sync and hygiene

| Check | Result |
| --- | --- |
| `origin/main` at branch start | `577c85c2` (PR #468 free-tier memory efficiency). Ledger tip text then named `6404e273` (PR #467); noted. During investigate, `origin/main` advanced; this branch fast-forwarded with uncommitted records to `5778a896` (PR #471 Breezy reader). Ledger tip text at records time still named `2e976a8a` (PR #470). |
| Main folder | On `main`, clean, already equal to `origin/main`. |
| Worktrees | brand-logo, breezy-plan, composer-credibility, employer-demo, jazzhr-plan, jazzhr-reader (detached), ux-demo intact. memory-efficiency worktree already gone after PR #468. Other worktrees left untouched. |
| Leftover merged DC branch | `data/us-state-dc-maximize-investigate` (`52e1fd9d`, ancestor of `main`, PR #462) deleted locally and on origin. |
| `data/us-state-dc-wave1-onboard` | Already gone locally and on origin (PR #465, `b0dcb094`). |
| Leftover folders | Empty `AidJobsGit-ashby-p4` / `ashby-reader` / `bamboohr-redwoods` left; `AidJobsGit-seo-island` and `AidJobsGit-tbt` left. |
| Archives | `C:\Users\DELL\aidjobs-backups` intact (10 dumps; names/sizes listed only). |
| Branch | `data/us-state-dc-pack2-investigate` from `origin/main`. |

### 0.2 DC Live recount

Artefact: `docs/architecture/source-survey/us-state-dc100-live-recount.csv`. Counted from Pack 1 onboard CSV, already-Live DC boards, BambooHR Wave A ICCT/CIVIC, and org_focus live names. No production write. No admin sign-in.

| Bucket | Orgs | Count |
| --- | --- | --- |
| Pack 1 net-new | CSIS, APHA, NPR, Democracy Forward, Aspira, Partnership for Public Service, ONE Campaign, American Flood Coalition, Reproductive Freedom for All, Global Fishing Watch, Just Vision | **11** |
| Already Live before Pack 1 | World Central Kitchen, C4ADS, Evidence Action (kept `7a4f7997`) | **3** |
| BambooHR Wave A, DC EIN | ICCT `620c845d` tenant `icct`; CIVIC `b13cc73b` tenant `civilians` | **2** |
| Other Live, clearly DC HQ / DC IRS | World Resources Institute `6f6fcfe8` (EIN `521257057`, Washington DC). Already Live; do **not** add a second source. | **1** |
| **DC Live now** | | **17** |
| Gap to floor 100 | | **83** |

Prior estimate ≈ **16** omitted already-Live WRI. Live sources remain **133** (132 active, Oxfam GB paused) from the Last Mile Health record. Last Mile Health is not a DC org.

No other live org_focus name matched a DC IRS HQ clearly enough to add. Nature Conservancy / Winrock / HRW / Clinton / Omidyar are Live and are not DC IRS HQ for this scoreboard.

One primary source per org: Evidence Action trailing-slash duplicate stays dropped. WRI Workday recheck must not create a second WRI source. Proposed Pack 2 tenants are not already Live under another slash/host/tenant form.

### 0.3 Pack 2 BambooHR cool-down (AidJobsBot, fail closed)

Artefact: `docs/architecture/source-survey/us-state-dc100-pack2-bamboohr-cooldown.csv`.  
For each tenant: GET robots, then `/careers` and `/careers/list` only. Raw captures stay gitignored under `tools/survey/raw/dc-pack2-bamboohr-cooldown/`. Fixtures stay out of git until the approved allowlist plan.

| Org | Tenant | Robots | Careers / list | Jobs | Labels | Decision |
| --- | --- | --- | --- | --- | --- | --- |
| Refugees International | `refugeesinternational` | 200 allowed | 200 / 200 JSON | **1** | Full-Time | **propose allowlist** |
| 350.org | `350` | 200 allowed | 200 / 200 JSON | **1** | Contractor | **propose allowlist** |
| Together for Girls | `togetherforgirls` | 200 allowed | 200 / 200 JSON | **2** | Full-Time, Contractor | **propose allowlist** |
| Luminate Foundation | `luminate` | 200 allowed | 200 / 200 JSON | **1** | Full-Time | **propose allowlist** |
| Presidents Alliance | `presidentsalliance` | 200 allowed | 200 / 200 JSON | **1** | Full-Time | **hold** — EIN unbound to DC eligible-with-finance; do not invent an EIN |
| ICCT | `icct` | 200 allowed | 200 / 200 JSON | **5** | Full-Time, Intern | **already Live** `620c845d`; do not re-allowlist |
| CIVIC | `civilians` | 200 allowed | 200 / 200 JSON | **8** | RFP, Full-Time | **already Live** `b13cc73b`; do not re-allowlist |

Employment labels seen are already covered by the existing reader (`Full-Time`, `Contractor`, `Intern`; `RFP` dropped). No new employment-label failure mode. No reader change in this investigate.

Expected Pack 2 volume if all four onboard cleanly: **~5** jobs (live counts; will drift).

### 0.4 Continued discover

Queue regenerated locally: **4,409** DC eligible-with-finance (`us-state-dc100-queue.csv`, gitignored).

`python tools/survey/us_state_dc100.py discover --resume --target 250 --limit 80` checked **80** orgs and added **0** shortlist rows. Shortlist remains **30**. Overflow remains **0**. Skips rose to **136** (no_website / zero_jobs / robots_refused / ats_zero_jobs dominate). Stop reason: recorded `--limit 80` after a barren slice.

Because that pass added little, one further targeted/curated pass ran before this plan.

**Curated HQ re-bind + cool-down:** 62/74 bound. Cool-down **20/62** ok — same yield as wave 1. No new existing-reader board to merge. New America stayed off the shortlist (`name_mismatch` on the careers host). EDF wrong EIN bind rejected again.

**Targeted probes:** `us-state-dc100-discovery-wave2-cooldown.csv` (77 rows). High-profile DC HQs (Urban Institute, Atlantic Council, Carnegie, Freedom House, CAP, NDI, IRI, Pew, AEI, EPI, UN Foundation, Global Impact, NED, Share Our Strength, GlobalGiving, Pathfinder, Digital Promise, ULI, InterAction, immigration councils, PADF) did not yield a new Greenhouse/Lever/Workable/Ashby board with jobs.

Hits from the targeted pass:

| Org | Result | Pack |
| --- | --- | --- |
| Brookings Institution | `/jobs` welcome page still 0 counted; `/jobs/search` **3** jobs (Senior Director of Government Affairs; Board Relations Coordinator; Systems Analyst, Enterprise Applications). Robots allowed. | Hold: `careers-brookings.icims.com` is outside iCIMS `ELIGIBLE_HOSTS`. Later host-expand pack (NRDC pattern), then named W-40. Not Pack 2. |
| Results for America | Greenhouse **2** jobs, both Washington DC | Hold: EIN not bound to DC eligible-with-finance. Do not invent an EIN. |
| New America | Careers page **1** JazzHR job (Senior Visual Designer and Brand Lead). `newamerica.applytojob.com/apply` returned JazzHR marketing HTML. | **Later JazzHR pack**. Reader is Live (`JazzHRFeedReader`). Do not onboard here. CA JazzHR leftovers stay later. |

**New Tier A ready for a later named W-40 with no further reader/host work:** none this wave.

### 0.5 Holds and rejects

**Holds:** Presidents Alliance (unbound EIN); Brookings (iCIMS host gate; 3 jobs); Results for America (unbound EIN); ClearPath / All Above All (Rippling, no reader); Sabin (Paylocity, name mismatch); WRI Workday (already Live; Cloudflare/zero on recheck); Search for Common Ground / Verra (BambooHR marketing / vendor closed); TrustAfrica / Vital Voices / Merit America (zero jobs); ActionAid USA zero-job (Wave B stays out).

**Rejects (never onboard):** Engine, Celsius, Blockchain, Fernandez (company tenants); Helvetas USA (Swiss URL); IDLO name mismatch; EDF wrong EIN bind; IRI curated bind landed on REWIRING AMERICA INC.

### 0.6 Rejected alternatives

| Option | Why reject |
| --- | --- |
| Allowlist ICCT / CIVIC again | Already Live Wave A; recheck only |
| Allowlist Presidents Alliance now | EIN unbound; inventing an EIN is forbidden |
| Allowlist zero-job / marketing tenants | Empty or non-JSON boards fail closed |
| Second BambooHR reader or all-tenant widen | Existing reader + per-tenant cool-down is the CA pattern |
| One giant W-40 for Pack 2 + Brookings + JazzHR + Rippling | Approval hygiene; CA wave packs worked |
| Onboard New America in Pack 2 | JazzHR later named pack |
| Onboard Brookings in Pack 2 | Different reader gate; host expand first |
| Count WRI twice | Already Live; one primary source |
| Stop maximize because discover added 0 | Floor is 100 Live orgs; keep later discover/curated waves |

---

## 1. Build sequence after plan approve (allowlist code PR)

**Base tip at investigate:** current `origin/main` at build start (`5778a896`, PR #471). Allowlist branch `data/us-state-dc-pack2-allowlist` starts from investigate records `f4f6bc3b` so the approved plan is present for review. Records PR #472 stays unmerged.

### 1.0 Phase 0 result (10 December 2026, AidJobsBot)

Re-GET robots + `/careers` + `/careers/list` for the four proposed tenants only. Raw JSON stays gitignored under `raw-html/bamboohr-dc-pack2-cooldown-2026-12-10/`. All four stayed robots-allowed with jobs > 0, so none were dropped. Fixtures copied verbatim to `apps/backend/tests/fixtures/bamboohr/{tenant}-careers-list.json`.

| Tenant | Jobs | Sample titles | Labels |
| --- | --- | --- | --- |
| `refugeesinternational` | **1** | Accountant (updated position description and salary) | Full-Time |
| `350` | **1** | Campaigner, Brazil | Contractor |
| `togetherforgirls` | **2** | Project Manager, Data to Advocacy; Consultancy to Support Brave Movement Expansion in Europe through Mapping and Awareness-Raising | Full-Time, Contractor |
| `luminate` | **1** | Associate Director, People | Full-Time |

Employment labels remain covered by the existing reader. No path, admission, or employment-parser change.

### 1.1 Phase 0 cool-down (ops, under AidJobsBot)

Re-GET robots + `/careers` + `/careers/list` for the four proposed tenants only. Drop any tenant whose jobs fall to 0 or whose robots refuse. Do not substitute ad hoc tenants.

Save verbatim JSON under gitignored `raw-html/bamboohr-dc-pack2-cooldown-YYYY-MM-DD/` (or the survey raw path). Copy fixtures into `apps/backend/tests/fixtures/bamboohr/{tenant}-careers-list.json`.

### 1.2 Code (mirror CA allowlist)

1. Expand `ELIGIBLE_TENANTS` by the four proposed tenants only, keeping the current set:  
   `eastwestcenter`, `civilians`, `icct`, `humanappeal`, `globalfundforwomen`, `edifyorg`, `ylabs`, `textileexchange`, `globalenergymonitor`, `savetheredwoods`, plus `refugeesinternational`, `350`, `togetherforgirls`, `luminate`.
2. Update the reader docstring (still not all BambooHR).
3. No change to path rules, `careers_list_url`, admission, or employment parser unless Phase 0 proves a new failure mode (then stop and ask).
4. Tests in `test_bamboohr.py`:
   - allowlist equals the expanded set;
   - each new tenant: `eligible_careers_url` true for `/careers`; false for `/careers/{id}`, `/careers/list`, bare host;
   - fixture parse: row count matches `totalCount` / `result` length; sample titles;
   - non-allowlisted tenant still ineligible;
   - Wave A + CA regressions kept.
5. Docs in the same code PR: this plan Status → allowlist **Building** / **Done** (code only); ledger pointer; no onboard.

### 1.3 Out of the allowlist PR

- Production probe / Activate / crawl / Package 4.
- ICCT / CIVIC re-allowlist.
- Presidents Alliance.
- CLEAR Global / ActionAid Wave B.
- Brookings iCIMS host expand.
- New America / CA JazzHR leftovers.
- Rippling / Paylocity / SmartRecruiters / Cornerstone / Workday expand.
- Breezy reader work.

---

## 2. Onboard sequence after Render Live (separate named W-40)

After the user confirms Render Live on the tip that includes the four-tenant expand, and after a named W-40 approve for those boards only:

1. Cool-down re-check under AidJobsBot.
2. Probe → pending → Activate → first crawl, one board at a time or spaced.
3. Store `https://{tenant}.bamboohr.com/careers`.
4. `org_type`: `ingo` for Refugees International, 350.org, Together for Girls; `foundation` for Luminate.
5. `source_type`: `api`.
6. Hold any board that admits 0.
7. Sign out after admin work.

Recommended onboard table (after Live):

| Organisation | `careers_url` | `org_type` | `source_type` |
| --- | --- | --- | --- |
| Refugees International | `https://refugeesinternational.bamboohr.com/careers` | `ingo` | `api` |
| 350.org | `https://350.bamboohr.com/careers` | `ingo` | `api` |
| Together for Girls | `https://togetherforgirls.bamboohr.com/careers` | `ingo` | `api` |
| Luminate Foundation | `https://luminate.bamboohr.com/careers` | `foundation` | `api` |

---

## 3. Package 4 after onboard

`org_focus` for each new `source_id`; `EXPECTED_LIVE_SOURCE_IDS` lock; artefact such as `us-state-dc100-onboard-pack2-bamboohr.csv`; ledger + strategy §14 update. Separate records PR after onboard.

---

## 4. Later packs (not this plan's build)

1. Continued DC discover / curated waves toward and past 100 Live.
2. Brookings iCIMS host expand, then named W-40 if jobs still hold.
3. Results for America only after a real DC EIN bind.
4. New America later JazzHR pack; CA JazzHR leftovers stay later.
5. Rippling / Paylocity / Workday only if growth order elevates them.
6. Presidents Alliance only after a real DC EIN bind and a later allowlist rank.

---

## 5. Copy-ready approval lines

**Plan approve (next user decision):**

> Approve DC discovery wave 2 plan `docs/architecture/dc-discovery-wave2-plan.md`. This covers the later Pack 2 BambooHR allowlist build for `refugeesinternational`, `350`, `togetherforgirls`, and `luminate` only, plus fixtures, tests, independent review, and review fixes. It does not cover Render Live, W-40, Package 4, ICCT/CIVIC re-allowlist, Presidents Alliance, Brookings, or New America.

**Merge approve (later, after the allowlist PR exists):**

> Approve merge of the Pack 2 BambooHR allowlist PR at head `<SHA>`.

**Render Live (later):**

> Confirm Render Live on `<SHA>` that includes the Pack 2 BambooHR allowlist.

**Named W-40 Pack 2 (later):**

> Approve named W-40 for Pack 2 BambooHR boards only: Refugees International, 350.org, Together for Girls, Luminate Foundation — probe → pending → activate → first crawl; then Package 4 records PR.

**Named W-40 other packs (later, separate):**

> Approve named W-40 only for the boards named in that later pack (Brookings after host expand; New America JazzHR; any new Tier A). Not one giant W-40.
