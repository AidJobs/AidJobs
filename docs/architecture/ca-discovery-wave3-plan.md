# CA discovery wave 3 — dual pack (existing-reader Tier A + ranked unlocks)

**Status:** Tier A onboard **Done** 9 December 2026 (+104 jobs; six boards). Track B Jobvite Earthjustice allowlist + W-40 **Done** 9 December 2026 (+14 jobs; source `b822e608`; [PR #440](https://github.com/AidJobs/AidJobs/pull/440) Live on `e869c4b9`).
**Why:** CA Live scoreboard was **40 orgs / 398 open jobs** at investigate (gap to 100 = **60**). User approved investigate as a dual pack, then approved this plan.

**Hard rules:** honest crawler identity only; robots/refusals fail closed; no UA spoof / challenge solve / IP rotate; company/gov/aggregator/name↔slug gates; Package 4 `org_focus` on every new source; **no production probe / Activate / crawl / jobs DB write** until a separate onboard approve that names the boards.

**Recommendation (locked):**

| Track | Action | CA orgs | Est. open jobs | Engineering |
| --- | --- | --- | --- | --- |
| **A — onboard** | Six Tier A (GH/Lever already Live) | **+6** → ~46 | **~104** | Ops only |
| **B — code** | Jobvite allowlist `earthjustice` + table DOM parse | **+1** → ~47 | **~14** | This PR |
| **Defer** | Recruitee / Paycom / Cornerstone / Ashby / EDF robots / BambooHR zero-job | 0–few | low/blocked | High effort |

## 0. Investigation notes (9 December 2026)

`discover --resume --target 160 --limit 50` → **0** new shortlist rows (still **100**); skips **228**. Targeted GH/Lever slug probes + EIN bind produced six Tier A. AidJobsBot cool-down green for all Tier A; Earthjustice board 200 / **14** jobs (robots 404 — same class as Prosper). Earthjustice listing uses `table.jv-job-list` (Prosper uses `div.jv-job-list`) — parser updated in track B.

### Tier A

| Org | Reader | URL | Jobs |
| --- | --- | --- | --- |
| PEOPLE ASSISTING THE HOMELESS (`953950196`) | Greenhouse | `https://job-boards.greenhouse.io/epath` | 77 |
| LUCAS MUSEUM OF NARRATIVE ART (`455600818`) | Lever | `https://jobs.lever.co/lucasmuseum` | 10 |
| CODE FOR AMERICA LABS (`271067272`) | Greenhouse | `https://job-boards.greenhouse.io/codeforamerica` | 9 |
| SAN FRANCISCO MUSEUM OF MODERN ART (`941156300`) | Lever | `https://jobs.lever.co/sfmoma` | 4 |
| ACLU FOUNDATION OF NORTHERN CALIFORNIA (`940279770`) | Greenhouse | `https://job-boards.greenhouse.io/aclunc` | 3 |
| CALIFORNIA ASSOCIATION OF FOOD BANKS (`680392816`) | Greenhouse | `https://job-boards.greenhouse.io/californiaassociationoffoodbanks` | 1 |

Artefacts: `us-state-ca100-discovery-wave3-candidates.csv`, `us-state-ca100-discovery-wave3-cooldown.csv`.

### Track B (this PR)

Add `earthjustice` to `ELIGIBLE_ACCOUNTS`; accept `.jv-job-list` (div or table); read sibling `td.jv-job-list-location` for table rows; verbatim fixture + tests.

## 1. Sequence

### 1.A Tier A onboard (separate onboard approve; no code)

Re-check cool-down → W-40 probe → pending → activate → first crawl for the six URLs (largest first) → Package 4 records PR (`EXPECTED` **115** if all six land).

### 1.B Jobvite Earthjustice (this PR)

CI → merge → Render Live → **separate** W-40 for `https://jobs.jobvite.com/earthjustice/jobs` only → Package 4 (+1).

## 3. Onboard prompts

### Tier A

> Approve W-40 onboard CA discovery wave 3 Tier A only (plan `ca-discovery-wave3-plan.md`): PATH `https://job-boards.greenhouse.io/epath`; Lucas Museum `https://jobs.lever.co/lucasmuseum`; Code for America `https://job-boards.greenhouse.io/codeforamerica`; SFMOMA `https://jobs.lever.co/sfmoma`; ACLU NC `https://job-boards.greenhouse.io/aclunc`; California Association of Food Banks `https://job-boards.greenhouse.io/californiaassociationoffoodbanks` — probe → pending → activate → first crawl; then Package 4 records PR. No Jobvite in this onboard.

### Earthjustice after Render Live

> Approve W-40 onboard Earthjustice only at `https://jobs.jobvite.com/earthjustice/jobs` after Jobvite allowlist PR is Live on Render — probe → pending → activate → first crawl; Package 4 for that source_id.
