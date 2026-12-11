# DC discovery wave 1 — maximize packs (Washington DC)

**Status:** Pack 1 onboard **Done** 10 December 2026 (cool-down 14/15; Brookings dropped; 11 net-new Live + WCK/C4ADS already Live; Evidence Action duplicate soft-deleted). Package 4 in this records PR. Pack 2 BambooHR W-40 Done 10 December 2026 (Refugees International, 350.org, and Luminate Foundation Live; Together for Girls held). Allowlist merged as `28b975c5` (PR #474). Records PR #476 merged as `ec801620` at approved head `5ecc60d6`. See `dc-discovery-wave2-plan.md`.  
**Why:** User decision 10 December 2026 — next USA state unit is **Washington DC** (not TX/NY). Ambition is a thorough clean sweep / **maximize** (floor 100 Live orgs, keep going), not stop at 100 shortlist rows. CA JazzHR leftovers (Living Goods, TechSoup, …) stay deferred until JazzHR reader. Method mirrors CA discovery waves: IRS queue + P0b verify + curated HQ track + quality gates; onboard in **wave packs**, not one giant W-40.

**Hard rules (already decided):** honest crawler identity only; robots and refusals fail closed; no UA spoof / challenge solve / IP rotate; company/gov/aggregator/school/hospital/name↔slug gates; Package 4 `org_focus` on every new source; **no production probe / Activate / crawl / jobs DB write** until a separate onboard approve that names the boards. Prefer existing readers; do **not** block DC maximize on new ATS readers (Rippling / Paylocity / SmartRecruiters / Cornerstone stay later packs).

**User decisions this plan needs (only these):**
1. ~~**Approve this plan**~~ — **Done** 10 December 2026 (with Pack 1 onboard approve the same day). Covers cool-down re-check, W-40 for named Tier A only, Package 4 records PR, independent review, merge naming the head. **No application-code PR** for Pack 1.
2. ~~**Onboard approve**~~ — **Done** 10 December 2026 for the fifteen Tier A URLs (Brookings dropped at cool-down → **fourteen** boards).
3. **Merge approval naming the head** of the Package 4 records PR after onboard.

**Recommendation (locked in this plan):** onboard **Pack 1 — Tier A existing readers** first (15 boards, ~159 jobs at investigate cool-down; ranked by jobs). Hold BambooHR as **Pack 2** (allowlist expand, like CA). Hold JazzHR / Workday-robots / Rippling / HTML-entity as later packs. Do **not** onboard until you explicitly approve onboard. Do **not** open one mega W-40 for every hold.

---

## 0. Investigation notes (10 December 2026)

### 0.1 Sync and decision

| Check | Result |
| --- | --- |
| `origin/main` | `f80593f7` (PR #457 JazzHR P1 cool-down) — current |
| Leftover CA/Redwoods merge branches | none on worktree list (orphan `AidJobsGit-bamboohr-redwoods` folder empty / not a git worktree) |
| Ledger + strategy | DC-next + maximize recorded |
| JazzHR CA leftovers | deferred (user) |

### 0.2 Method and artefacts

| Step | Result |
| --- | --- |
| Tooling | `tools/survey/us_state_dc100.py` from CA-100; floor **100**, default discover target **250**; overflow CSV; DC website seeds; host-cool continue (maximize) |
| `queue` | **4,409** DC eligible-with-finance → `us-state-dc100-queue.csv` (local; not committed). P0 table had 4,357 — same BMF vintage, small classify drift OK |
| P0b DC matches | **54** rows; verify → **26** shortlist / **28** skips |
| Curated HQ seed | 74 names → **62** EIN-bound; cool-down **20/62** ok |
| Targeted GH probes | Partnership for Public Service **6**; CSIS Greenhouse **26** (P0b own-site was empty) |
| Quality gates | company/gov/name↔slug; Engine/Celsius/Blockchain/Fernandez rejected |
| Shortlist (verified boards) | **30** (not yet 100 — maximize continues) |
| Overflow | **0** (shortlist still under floor) |
| Discover mid-queue | In progress / diminishing on top-finance (robots / no_website / ats_zero); path = keep walking + more targeted packs |

P0b ceiling reminder (strategy §12): DC easy matched boards were only **28** — discovery + curated must supply the rest toward 100 Live.

### 0.3 Tier A — Pack 1 probe-ready (existing readers; ranked by jobs)

Artefact: `docs/architecture/source-survey/us-state-dc100-discovery-wave1-candidates.csv` (tier A).

| Org (IRS) | System / reader | Store URL | Jobs | Notes |
| --- | --- | --- | --- | --- |
| EVIDENCE ACTION INC | Workable | `https://apply.workable.com/evidence-action` | **63** | P0b + curated |
| CENTER FOR STRATEGIC AND INTERNATIONAL STUDIES INC | Greenhouse | `https://job-boards.greenhouse.io/centerforstrategicandinternationalstudiesinc` | **26** | Targeted; replaces empty own-site |
| AMERICAN PUBLIC HEALTH ASSOCIATION INC | Greenhouse | `https://job-boards.greenhouse.io/americanpublichealthassociation` | **13** | |
| BROOKINGS INSTITUTION | iCIMS | `https://careers-brookings.icims.com/jobs` | **11** | Same family as NRDC Live; re-check JS/admit at onboard |
| NATIONAL PUBLIC RADIO INC | Greenhouse | `https://job-boards.greenhouse.io/nationalpublicradioinc` | **10** | |
| DEMOCRACY FORWARD FOUNDATION | Greenhouse | `https://job-boards.greenhouse.io/democracyforward` | **9** | Curated |
| ASPIRA ASSOCIATION INC | Greenhouse | `https://job-boards.greenhouse.io/aspira` | **6** | |
| PARTNERSHIP FOR PUBLIC SERVICE INC | Greenhouse | `https://job-boards.greenhouse.io/partnershipforpublicservice` | **6** | Targeted |
| THE ONE CAMPAIGN | Greenhouse | `https://job-boards.greenhouse.io/onecampaign` | **4** | Curated |
| AMERICAN FLOOD COALITION INC | Greenhouse | `https://job-boards.greenhouse.io/americanfloodcoalition` | **3** | |
| WORLD CENTRAL KITCHEN INCORPORATED | Workable | `https://apply.workable.com/world-central-kitchen/` | **2** | |
| REPRODUCTIVE FREEDOM FOR ALL FOUNDATION | Greenhouse | `https://job-boards.greenhouse.io/reproductivefreedomforall` | **2** | |
| GLOBAL FISHING WATCH INC | Greenhouse | `https://job-boards.greenhouse.io/globalfishingwatch` | **2** | |
| THE CENTER FOR ADVANCED DEFENSE STUDIES INC (C4ADS) | Greenhouse | `https://job-boards.greenhouse.io/c4ads` | **1** | |
| JUST VISION INC | Workable | `https://apply.workable.com/justvision` | **1** | |

Expected volume if all 15 onboard cleanly: **~159** jobs (live counts; will drift). DC Live scoreboard +15 orgs if all insert ≥1.

### 0.4 Ranked holds (later packs — not Pack 1)

| Pack | Orgs (examples) | Why | Next |
| --- | --- | --- | --- |
| **Pack 2 — BambooHR allowlist** | ICCT (6), CIVIC (8), Refugees International, 350.org, Together for Girls, Luminate; optional Presidents Alliance (bind EIN) | Needs allowlist + cool-down (CA pattern) | Separate allowlist PR + W-40 |
| **Pack 3 — JazzHR** | New America (~1 on careers); CA Living Goods / TechSoup | Wait JazzHR HTML reader Live | After JazzHR P2 |
| **Pack 4 — Workday / robots** | WRI Workday (zero/robots); Red Cross / Smithsonian / Aspen robots_refused | Fail closed | Revisit only with honest robots 200 |
| **Pack 5 — needs reader** | ClearPath / All Above All Rippling; Sabin Paylocity | No reader | Later growth order |
| **Rejects** | Engine / Celsius / Blockchain / Fernandez company boards; Helvetas USA→Switzerland URL; EDF→wrong EIN bind | Quality gates | Never onboard |

### 0.5 Path past 100 Live DC orgs (maximize sequencing)

1. **Pack 1** Tier A onboard (this plan) → ~15 Live.  
2. **Pack 2** BambooHR DC allowlist (mirror CA) → +6–8.  
3. **Continue discover** on IRS DC queue + website seeds + google-backed careers search until shortlist/overflow grow; quality every batch.  
4. **Curated waves** for remaining INGO/association/foundation HQ (EIN bind → cool-down → ATS).  
5. **JazzHR / Workday / Rippling** packs when readers or robots allow — do not block the floor-100 goal on them.  
6. After floor 100 Live: keep overflow shortlist and further packs (maximize).

Success metric for *this* investigate: largest honest Tier A + clear path past 100 — **not** exactly 100 shortlist rows today.

### 0.6 Rejected alternatives

| Option | Why reject |
| --- | --- |
| Next state TX/NY instead of DC | User chose DC 10 Dec 2026 |
| Stop discover at 100 shortlist | User maximize / clean sweep |
| One giant W-40 for all holds | Approval hygiene; CA wave packs worked |
| Onboard company P0b false positives | Engine/Celsius/Blockchain/Fernandez |
| Bundle JazzHR CA leftovers into DC | User deferred to JazzHR track |
| Bypass Red Cross / Smithsonian robots | Contract: fail closed |

---

## 1. Build / ops sequence (after plan approve)

**No application code for Pack 1.** Base tip: current `origin/main` at onboard start.

### 1.1 Re-check cool-down (ops, under AidJobsBot)

Re-GET robots + catalogue/API for each Pack 1 URL. If any job count is 0 or robots refuse, **drop that board** from the onboard wave — do not substitute ad hoc.

### 1.2 W-40 onboard (separate onboard approve)

Signed-in admin, read-only browser guard for verification after. Order = largest jobs first (Evidence Action → … → Just Vision). Per board: probe → pending → activate → first crawl. `org_type` **ingo** except Democracy Forward / Reproductive Freedom for All → **foundation**. `source_type` **api** except Brookings iCIMS → **html**. Sign out when the wave finishes.

### 1.3 Package 4 records PR

`org_focus` for each new `source_id`; artefact `us-state-dc100-onboard-discovery-wave1.csv`; ledger + strategy update; this plan Status **Done (onboard Pack 1)**.

### 1.4 After merge

Fast-forward main folder (check local changes first); delete merged branch; confirm archives intact.

---

## 2. Later (not this plan)

1. Pack 2 BambooHR DC allowlist — see `dc-discovery-wave2-plan.md` (investigate Done; plan approved; allowlist merged as `28b975c5`; W-40 Done for Refugees International, 350.org, and Luminate Foundation; Together for Girls held; records PR #476 merged as `ec801620`).  
2. Continued DC discover / curated waves (overflow past 100).  
3. JazzHR reader then New America + CA leftovers.  
4. Workday / Rippling / Paylocity only if growth order elevates them.  
5. Next state after DC maximize path is healthy.

---

## 3. Onboard prompt (copy) — after plan approve

> Approve W-40 onboard DC discovery wave 1 Pack 1 Tier A only (plan `dc-discovery-wave1-plan.md`): the fifteen boards in `us-state-dc100-discovery-wave1-candidates.csv` with `tier=A` / `decision=propose_probe`, in jobs-descending order starting Evidence Action Workable through Just Vision Workable — probe → pending → activate → first crawl; then Package 4 records PR. No BambooHR / JazzHR / Workday / company rejects; no new readers.
