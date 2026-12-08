# CA discovery wave 1 — probe-ready pack (IRS beyond shortlist)

**Status:** Onboard **Done** 8 December 2026 (W-40 four Tier A; +19 jobs). Plan approved same day. Awaiting records PR merge.  
**Why:** CA-100 §13.4 step 5 — clean shortlist pool alone cannot hit 100 Live CA orgs. Wave 1 continues IRS CA queue / careers discovery **beyond** the original 100 shortlist, quality-gates hits, and packages boards that existing readers can already take.

**Hard rules (already decided):** honest crawler identity only; robots and refusals fail closed; no UA spoof / challenge solve / IP rotate; company/gov/aggregator/name↔slug gates; Package 4 `org_focus` on every new source; **no production probe / Activate / crawl / jobs DB write** until a separate onboard approve that names the boards. Prefer existing readers; do **not** block the CA-100 goal on new ATS readers (Cornerstone / Paycom / Recruitee / Jobvite expand stay later tracks).

**User decisions this plan needs (only these):**
1. ~~**Approve this plan**~~ — **Done** 8 December 2026. Covers Phase 0 cool-down (already run under AidJobsBot in investigate; re-check at onboard if stale), then **separate** W-40 onboard for the four Tier A boards only, Package 4 records PR, independent review of that records PR, and merge naming the head. **No code PR** (Greenhouse / Workable / Lever already Live).
2. **Onboard approve** (next) naming the four Tier A URLs — probe → pending → activate → first crawl.
3. **Merge approval naming the head** of the Package 4 records PR after onboard.

**Recommendation (locked in this plan):** onboard the **four Tier A** boards in one W-40 wave (~19 jobs live at cool-down). Hold Jobvite Earthjustice / Cornerstone Packard / Paycom LifeMoves / Recruitee Baker Street / broken Homebridge for later tracks. Do **not** open a new reader PR in this step. Do **not** onboard until you explicitly approve onboard.

---

## 0. Investigation notes (8 December 2026)

### 0.1 Method

| Step | Result |
| --- | --- |
| IRS EO BMF `eo1`–`eo4` present under `tools/survey/raw/` | Used |
| `us_state_ca100.py queue` | **50,259** CA eligible-with-finance → `us-state-ca100-queue.csv` (local; not committed) |
| `discover --resume --target 125 --limit 60` | Checked **60** new queue rows beyond shortlist+skips; **+2** shortlist hits only (both quality-rejected below) |
| Manual / web careers finds + EIN match into queue | Four Tier A boards with ready readers; several holds |
| AidJobsBot cool-down on Tier A | robots + board + feed/API all HTTP 200; job counts below |
| Shortlist hygiene | Removed Packard + DAP Health false positives from `us-state-ca100-shortlist.csv` (back to **100**); skips annotated `discovery-wave1` |

Discover alone is a weak hit-rate on high-finance foundations (many `no_website` / zero ATS). Wave 1 therefore **combines** bounded queue discover with targeted careers search and IRS EIN binding — same quality gates as Batch 1/2.

### 0.2 Tier A — probe-ready (existing readers; cool-down Verified)

| Org (IRS name) | Alias | System / reader | Store URL | Jobs live | Evidence |
| --- | --- | --- | --- | --- | --- |
| MISSION GRADUATES (`237172909`) | — | Lever / `lever-feed` | `https://jobs.lever.co/missiongraduates` | **16** | API `mode=json` 200; SF youth/education nonprofit |
| UPSTART BAY AREA (`263094076`) | UpStart Lab | Greenhouse / `greenhouse-feed` | `https://job-boards.greenhouse.io/upstartlab` | **1** | boards-api 200; slug `upstartlab` ↔ org alias |
| TILTING FUTURES INCORPORATED (`263161342`) | — | Greenhouse / `greenhouse-feed` | `https://job-boards.greenhouse.io/tiltingfuturescareers` | **1** | boards-api 200; slug `tiltingfuturescareers` (not `tiltingfutures`) |
| PEOPLE FOR OPEN SPACE INC (`941676747`) | Greenbelt Alliance | Workable / `workable-feed` | `https://apply.workable.com/greenbelt-alliance/` | **1** | widget API 200; IRS legal name ≠ DBA (bind EIN 94-1676747) |

Expected volume if all four onboard cleanly: **~19** jobs (live counts; will drift). CA scoreboard +4 orgs if all insert ≥1.

Artefact: `docs/architecture/source-survey/us-state-ca100-discovery-wave1-candidates.csv`.

### 0.3 Holds / rejects (not this onboard)

| Org | Why | Next track |
| --- | --- | --- |
| EARTHJUSTICE Jobvite (~14) | `ELIGIBLE_ACCOUNTS = {prosperglobal}` only | Jobvite allowlist expand + cool-down (like BambooHR CA) — **recommend after** this wave or parallel only with its own plan |
| DAVID AND LUCILE PACKARD FOUNDATION Cornerstone/CSOD (~7) | No Cornerstone reader | Hold; do not general-html probe |
| LIFEMOVES Paycom | `lifemoves.org/join-the-team/` embeds Paycom ATS; no Paycom reader | Hold |
| BAKER STREET FOUNDATION Recruitee (2) | Shortlist `needs_reader`; no Recruitee plugin | Hold |
| HOMEBRIDGE INC | Careers page Greenhouse embed `for=homebridge` but boards-api **404** | Hold until board token works |
| DAP HEALTH INC → `dsh.ca.gov` | Discover gov false positive | **Rejected**; removed from shortlist |

### 0.4 What this wave does *not* claim

- Does not finish CA-100 (gap after BambooHR six + this four still large).
- Does not replace Excel do-now/later or BambooHR W-40 (those stay on their tracks).
- Remaining shortlist “ready_now” rows that look like company boards (GitLab, Compass, Mercury, …) stay under prior quality reject / already-live rules — **not** re-proposed here.
- Queue CSV and IRS raw downloads stay local / gitignored as before.

### 0.5 Rejected alternatives

| Option | Why reject |
| --- | --- |
| Onboard discover’s Packard + DAP Health | Cornerstone / gov false positive |
| Expand discover limit to hundreds in this investigate | Diminishing returns vs targeted finds; refusals risk; user asked probe-ready pack now |
| Bundle Earthjustice Jobvite allowlist into this plan | Separate cool-down + code PR; would delay the four ready boards |
| Build Paycom / Cornerstone / Recruitee readers now | Growth rule: do not block CA-100 on new readers |
| Skip EIN bind for Greenbelt Alliance | Must store IRS EIN `941676747` (People for Open Space), not Laguna Greenbelt |

---

## 1. Build / ops sequence (after plan approve)

**No application code.** Base tip: current `origin/main` at onboard start.

### 1.1 Re-check cool-down (ops, under AidJobsBot)

Re-GET robots + catalogue/API for the four Tier A URLs. If any job count is 0 or robots refuse, **drop that board** from the onboard wave and take the next held candidate only after a fresh investigate — do not substitute ad hoc.

### 1.2 W-40 onboard (separate onboard approve)

Signed-in admin, read-only browser guard for verification after:

For each Tier A URL only, in this order (largest first):

1. Mission Graduates — Lever  
2. UpStart Bay Area — Greenhouse  
3. Tilting Futures — Greenhouse  
4. Greenbelt Alliance — Workable  

Per board: probe → pending → activate → first crawl → review listing complete / counted / fill rates. Sign out when the wave finishes.

`org_type`: **ingo** for all four. `source_type`: **api**.

### 1.3 Package 4 records PR

`org_focus` for each new `source_id`; artefact `us-state-ca100-onboard-discovery-wave1.csv`; ledger + strategy §13 update; point at this plan Status **Done (onboard)**.

### 1.4 After merge

Fast-forward main folder (check local changes first); delete merged branch; confirm archives intact.

---

## 2. Later (not this plan)

1. Jobvite Earthjustice allowlist expand (mirror BambooHR CA pattern).  
2. Continued CA discovery wave 2 (deeper queue + more targeted search; same quality gates).  
3. Zero-job BambooHR recheck; CLEAR/ActionAid Wave B.  
4. Paycom / Cornerstone / Recruitee only if growth order elevates them.  
5. Next state after CA-100 path is healthy (recommend TX or NY per strategy).

---

## 3. Onboard prompt (copy)

> Approve W-40 onboard CA discovery wave 1 Tier A only (plan `ca-discovery-wave1-plan.md`): Mission Graduates `https://jobs.lever.co/missiongraduates`; UpStart Bay Area `https://job-boards.greenhouse.io/upstartlab`; Tilting Futures `https://job-boards.greenhouse.io/tiltingfuturescareers`; Greenbelt Alliance `https://apply.workable.com/greenbelt-alliance/` — probe → pending → activate → first crawl; then Package 4 records PR. No other boards; no new readers.
