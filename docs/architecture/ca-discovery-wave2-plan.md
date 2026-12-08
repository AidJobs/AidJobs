# CA discovery wave 2 — probe-ready pack (IRS beyond shortlist)

**Status:** Onboard **Done** 9 December 2026 (W-40 seven Tier A; +54 jobs). Plan approved same day. Awaiting records PR merge.  
**Why:** CA-100 §13.4 step 5 continued — shortlist + wave 1 alone leave a large gap. Wave 2 packages more boards that **existing** Greenhouse / Lever readers can already take, after AidJobsBot cool-down and IRS EIN quality gates.

**Hard rules (already decided):** honest crawler identity only; robots and refusals fail closed; no UA spoof / challenge solve / IP rotate; company/gov/aggregator/name↔slug gates; Package 4 `org_focus` on every new source; **no production probe / Activate / crawl / jobs DB write** until a separate onboard approve that names the boards. Prefer existing readers; **Jobvite Earthjustice stays the held ATS track** (own allowlist plan later — not this wave). Do **not** block CA-100 on Cornerstone / Paycom / Recruitee / Jobvite expand in this step.

**User decisions this plan needs (only these):**
1. ~~**Approve this plan**~~ — **Done** 9 December 2026. Covers Phase 0 cool-down (already run under AidJobsBot in investigate; re-check at onboard if stale), then **separate** W-40 onboard for the seven Tier A boards only, Package 4 records PR, independent review of that records PR, and merge naming the head. **No code PR** (Greenhouse / Lever already Live).
2. ~~**Onboard approve**~~ — **Done** 9 December 2026 (signed-in admin): seven Tier A URLs — probe → pending → activate → first crawl (+54 jobs).
3. **Merge approval naming the head** of the Package 4 records PR after onboard.

**Recommendation (locked in this plan):** onboard the **seven Tier A** boards in one W-40 wave (~55 jobs live at cool-down). Hold Earthjustice Jobvite / Arc Institute (P0 hospital code) / Asian Health Services (clinic) / Sierra Club (entity mismatch). Do **not** open a new reader or Jobvite allowlist PR in this step. Do **not** onboard until you explicitly approve onboard.

---

## 0. Investigation notes (9 December 2026)

### 0.1 Method

| Step | Result |
| --- | --- |
| Prior state | Wave 1 four Live; BambooHR Package 4 merged `edcb9b7a`; `EXPECTED` **102**; Live sources **101** active |
| CA queue | Existing `us-state-ca100-queue.csv` (**50,259**); not regenerated |
| `discover --resume --target 140 --limit 40` | Weak again; three raw “OK” hits were **quality-rejected** (aggregator / `dsh.ca.gov`); shortlist restored to **100**; skips annotated `discovery-wave2` |
| Targeted careers search + EIN bind | Seven Tier A with ready readers; four holds; three rejects |
| AidJobsBot cool-down on candidates | robots + feed/API HTTP 200 for all Tier A; job counts below |
| Earthjustice | Reconfirmed ~14 Jobvite openings; **still hold_allowlist** (user: stays held ATS track) |

Discover alone remains a weak hit-rate on high-finance rows. Wave 2 again **combines** bounded queue discover (hygiene only) with targeted careers search and IRS EIN binding — same quality gates as Batch 1/2 and wave 1.

### 0.2 Tier A — probe-ready (existing readers; cool-down Verified)

| Org (IRS name) | Alias | System / reader | Store URL | Jobs live | Evidence |
| --- | --- | --- | --- | --- | --- |
| CALIFORNIA ACADEMY OF SCIENCES (`941156258`) | — | Greenhouse / `greenhouse-feed` | `https://job-boards.greenhouse.io/californiaacademyofsciences` | **19** | boards-api 200; eligible CA queue |
| GLIDE FOUNDATION (`941156481`) | GLIDE | Lever / `lever-feed` | `https://jobs.lever.co/glide` | **15** | API `mode=json` 200; **P0 congregation_ntee_X exception** — operating SF social-services foundation (see §0.5) |
| HIVELY (`942379571`) | Child Care Links | Lever / `lever-feed` | `https://jobs.lever.co/Hively` | **10** | API 200; eligible; Alameda County family/childcare |
| CLIMATE CABINET EDUCATION (`923390074`) | Climate Cabinet | Greenhouse / `greenhouse-feed` | `https://job-boards.greenhouse.io/climatecabinet` | **5** | boards-api 200; IRS legal name ≠ DBA |
| HABITAT FOR HUMANITY INTERNATIONAL INC (`943088881`) | Habitat for Humanity Greater San Francisco | Greenhouse / `greenhouse-feed` | `https://job-boards.greenhouse.io/habitatforhumanitygreatersanfranciscoinc` | **2** | boards-api 200; SF-city affiliate EIN; slug matches GSF |
| COMMON FUTURE (`201544255`) | — | Lever / `lever-feed` | `https://jobs.lever.co/commonfuture` | **2** | API 200; eligible; economic equity |
| AI ALIGNMENT FOUNDATION (`933967552`) | — | Greenhouse / `greenhouse-feed` | `https://job-boards.greenhouse.io/aiaf` | **2** | boards-api 200; eligible; foundation |

Expected volume if all seven onboard cleanly: **~55** jobs (live counts; will drift). CA scoreboard +7 orgs if all insert ≥1.

Artefacts: `docs/architecture/source-survey/us-state-ca100-discovery-wave2-candidates.csv`, `us-state-ca100-discovery-wave2-cooldown.csv`.

### 0.3 Holds / rejects (not this onboard)

| Org | Why | Next track |
| --- | --- | --- |
| EARTHJUSTICE Jobvite (~14) | `ELIGIBLE_ACCOUNTS = {prosperglobal}` only | Jobvite allowlist expand + cool-down (separate plan) — **stays held** |
| ARC RESEARCH INSTITUTE / Arc Institute (~22 GH) | P0 `hospital_foundation_12` (medical research code) | Hold; revisit if medical-research orgs elevated |
| ASIAN HEALTH SERVICES (~30 Lever) | Community clinic / healthcare delivery | Hold (hospital-adjacent) |
| SIERRA CLUB Lever (~11) | CA queue has **Foundation** only; Lever tenant is Club | Hold until entity/EIN bind is safe |
| NLACRC / Gross Family / Nora Hurley | Discover aggregator / `dsh.ca.gov` | **Rejected**; removed from shortlist |

### 0.4 What this wave does *not* claim

- Does not finish CA-100 (gap after +7 still large).
- Does not ship Jobvite Earthjustice allowlist (explicit hold).
- Does not re-propose company-foundation shortlist boards (GitLab, Compass, Mercury, …).
- Queue CSV and IRS raw downloads stay local / gitignored as before.
- Remaining Excel later_* (Workday EDF, Deltek, Hurma, Breezy, zero-job BambooHR) stay on their tracks.

### 0.5 Rejected alternatives

| Option | Why reject |
| --- | --- |
| Bundle Earthjustice Jobvite allowlist into this plan | User: stays held ATS track; separate cool-down + code PR |
| Onboard Arc Institute on GH strength alone | Would override P0 hospital_foundation_12 without an explicit policy elevate |
| Onboard Asian Health Services | Clinic/hospital-adjacent; default hospital-out |
| Onboard Sierra Club on Foundation EIN | Name↔entity mismatch (Club board vs Foundation EIN) |
| Keep discover’s three OK rows on the shortlist | Aggregator / gov false positives (same class as wave 1 DAP Health) |
| Drop GLIDE for congregation NTEE | Product-wrong: GLIDE is an operating SF poverty/homelessness employer; recommend **include** with documented P0 exception |
| Expand discover limit further in this investigate | Diminishing returns vs targeted finds; connection resets; user asked probe-ready pack |

---

## 1. Build / ops sequence (after plan approve)

**No application code.** Base tip: current `origin/main` at onboard start.

### 1.1 Re-check cool-down (ops, under AidJobsBot)

Re-GET robots + catalogue/API for the seven Tier A URLs. If any job count is 0 or robots refuse, **drop that board** from the onboard wave and take the next held candidate only after a fresh investigate — do not substitute ad hoc.

### 1.2 W-40 onboard (separate onboard approve)

Signed-in admin, read-only browser guard for verification after:

For each Tier A URL only, in this order (largest first):

1. California Academy of Sciences — Greenhouse  
2. GLIDE Foundation — Lever  
3. Hively — Lever  
4. Climate Cabinet — Greenhouse  
5. Habitat for Humanity Greater San Francisco — Greenhouse  
6. Common Future — Lever  
7. AI Alignment Foundation — Greenhouse  

Per board: probe → pending → activate → first crawl → review listing complete / counted / fill rates. Sign out when the wave finishes.

`org_type`: **ingo** for Cal Academy / GLIDE / Hively / Climate Cabinet / Habitat GSF / Common Future; **foundation** for AI Alignment Foundation. `source_type`: **api**.

### 1.3 Package 4 records PR

`org_focus` for each new `source_id`; artefact `us-state-ca100-onboard-discovery-wave2.csv`; ledger + strategy §13 update; point at this plan Status **Done (onboard)**; `EXPECTED_LIVE_SOURCE_IDS` **109** if all seven land (102 + 7).

### 1.4 After merge

Fast-forward main folder (check local changes first); delete merged branch; confirm archives intact.

---

## 2. Later (not this plan)

1. Jobvite Earthjustice allowlist expand (mirror BambooHR CA pattern) — **held track**.  
2. Continued CA discovery wave 3 (deeper queue + more targeted search; same quality gates).  
3. Revisit Arc Institute / medical-research P0 code if product elevates that class.  
4. Sierra Club entity clarification (Foundation vs Club).  
5. Zero-job BambooHR recheck; CLEAR/ActionAid Wave B.  
6. Next state after CA-100 path is healthy (recommend TX or NY per strategy).

---

## 3. Onboard prompt (copy)

> Approve W-40 onboard CA discovery wave 2 Tier A only (plan `ca-discovery-wave2-plan.md`): California Academy of Sciences `https://job-boards.greenhouse.io/californiaacademyofsciences`; GLIDE `https://jobs.lever.co/glide`; Hively `https://jobs.lever.co/Hively`; Climate Cabinet `https://job-boards.greenhouse.io/climatecabinet`; Habitat for Humanity Greater San Francisco `https://job-boards.greenhouse.io/habitatforhumanitygreatersanfranciscoinc`; Common Future `https://jobs.lever.co/commonfuture`; AI Alignment Foundation `https://job-boards.greenhouse.io/aiaf` — probe → pending → activate → first crawl; then Package 4 records PR. No other boards; no Jobvite; no new readers.
