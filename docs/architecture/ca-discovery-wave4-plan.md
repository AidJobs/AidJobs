# CA discovery wave 4 — existing-reader Tier A + BambooHR Redwoods

**Status:** plan approved + merged 9 December 2026 ([PR #445](https://github.com/AidJobs/AidJobs/pull/445) `f2c4db58`). **Tier A onboard Done** 9 December 2026 (W-40 + Package 4). **Track B Done** 9 December 2026 — BambooHR allowlist [PR #447](https://github.com/AidJobs/AidJobs/pull/447); W-40 Save the Redwoods + Package 4 records after Render Live on `9377de2`.  
**Why:** CA Live from this stream ~**47** after wave 3 (gap to 100 ≈ **53**). Shortlist quality leftovers are company-tenant / already-live. Fresh boards found by targeted CA EO name → careers/ATS cool-down. Ashby / JazzHR readers continue in a **separate chat** — this wave does not wait on them.

**Hard rules:** honest crawler identity only; robots/refusals fail closed; no UA spoof / challenge solve / IP rotate; company/gov/aggregator/name↔slug gates; Package 4 `org_focus` on every new source; **no production probe / Activate / crawl / jobs DB write** until a separate onboard approve that names the boards.

**Recommendation (locked):**

| Track | Action | CA orgs | Est. open jobs | Engineering |
| --- | --- | --- | --- | --- |
| **A — onboard** | Three Tier A (GH/Lever already Live) | **+3** → ~50 | **~31** | Ops only |
| **B — code** | BambooHR allowlist `savetheredwoods` | **+1** → ~51 | **~1** | Small PR |
| **Defer** | JazzHR (Living Goods / TechSoup) → other chat; Ashby Agency Fund → other chat; wave-3 holds; BambooHR zeros | 0 now | — | Readers / later |

---

## 0. Investigation notes (9 December 2026)

Main folder on `origin/main` `68f9925a` (Ashby plan PR #443 left to the readers chat). Shortlist `quality_bucket` leftovers are blocked company tenants or already Live (Mozilla / CZI / Omidyar). Bounded slug + careers-hub cool-down under **AidJobsBot** produced three ready boards and one BambooHR expand.

BambooHR zero recheck: `maishameds` / `thousandcurrents` / `idinsight` still `totalCount` **0**. Living Goods / TechSoup JazzHR apply pages are **200** with job links (XML 404) — hold until JazzHR reader ships.

PRIMED Personio rejected (German diabetes clinic board). Rocketship Lever rejected (P0 education). Nonprofit Finance Fund Greenhouse skipped (no CA EO EIN bind).

### Tier A

| Org | EIN | Reader | URL | Jobs |
| --- | --- | --- | --- | --- |
| Larkin Street Youth Services | `942917999` | Greenhouse | `https://job-boards.greenhouse.io/larkinstreetyouthservices` | **13** |
| Model Evaluation and Threat Research (METR) | `991219864` | Lever | `https://jobs.lever.co/metr` | **7** |
| Esalen Institute | `946114235` | Lever | `https://jobs.lever.co/esalen` | **11** |

Artefacts: `us-state-ca100-discovery-wave4-candidates.csv`, `us-state-ca100-discovery-wave4-cooldown.csv`.

### Track B (this PR if approved with plan)

Add `savetheredwoods` to `ELIGIBLE_TENANTS`; cool-down fixture from `/careers/list` (1 job: Controller, San Francisco); tests; no W-40 in the code PR.

### Holds / rejects (unchanged or new)

| Item | Reason |
| --- | --- |
| Living Goods / TechSoup | JazzHR — other chat |
| Agency Fund Ashby | Ashby reader — other chat |
| Maisha / Thousand Currents / IDinsight | BambooHR zero openings |
| Arc / Asian Health / Sierra entity / Packard / LifeMoves / Baker Street / EDF | Wave 3 holds |
| PRIMED | Wrong-entity DE Personio board |
| Rocketship | P0 education |

---

## 1. Sequence

### 1.A Tier A onboard (separate onboard approve; no code)

Re-check cool-down → W-40 probe → pending → activate → first crawl for the three URLs (Larkin → Esalen → METR by size) → Package 4 records PR (`EXPECTED` **119** if all three land on tip that still has **116**).

### 1.B BambooHR Save the Redwoods (code PR)

CI → merge → Render Live → **separate** W-40 for `https://savetheredwoods.bamboohr.com/careers` only → Package 4 (+1 → **120** if A also landed).

---

## 2. Onboard prompts

### Tier A

> Approve W-40 onboard CA discovery wave 4 Tier A only (plan `ca-discovery-wave4-plan.md`): Larkin Street `https://job-boards.greenhouse.io/larkinstreetyouthservices`; Esalen `https://jobs.lever.co/esalen`; METR `https://jobs.lever.co/metr` — probe → pending → activate → first crawl; then Package 4 records PR. No BambooHR / JazzHR / Ashby in this onboard.

### Save the Redwoods after Render Live

> Approve W-40 onboard Save the Redwoods League only at `https://savetheredwoods.bamboohr.com/careers` after BambooHR allowlist PR is Live on Render — probe → pending → activate → first crawl; Package 4 for that source_id.

---

## 3. Rejected alternatives

| Alternative | Why rejected |
| --- | --- |
| Wait for Ashby/JazzHR before next CA wave | Scoreboard gap stays; readers chat owns those; strategy §13.4 |
| Onboard PRIMED / Rocketship / NFF | Identity / P0 education / EIN gates |
| Expand BambooHR zeros “for later” | Empty fixtures; recheck when totalCount > 0 |
| Large HTML re-probe of Excel Cloudflare holds | Already failed Phase 0; low ROI vs ready ATS |
