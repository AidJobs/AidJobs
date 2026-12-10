# Breezy listing reader plan (build-ahead)

**Status:** investigate **Done** 10 December 2026. Plan **approved** 10 December 2026 (JSON `/json` listing reader; Wave A = Map International; HTML listing kept as evidence, not Live `first_request`). Plan merged as `0f1fa157` ([PR #469](https://github.com/AidJobs/AidJobs/pull/469) at approved head `6fc35e0c`). **P1 cool-down Done** 10 December 2026 ([PR #470](https://github.com/AidJobs/AidJobs/pull/470) as `2e976a8a` at approved head `4d1773f2`). **P2 reader merged** as `5778a896` ([PR #471](https://github.com/AidJobs/AidJobs/pull/471) at approved head `39878d5c`). Render Live confirmed on `5778a896`. **P3 Wave A Done** 10 December 2026: MAP International source `4884a3d3-5c20-46ff-b956-58d4665aa3aa` / crawl `762bcae8-9e83-42f9-8ecd-16f354cde522`, 1 found / 1 inserted. Wave B stays later.  
**Capture (P1, Verified):** AidJobsBot via shared `fetch_url`. Map International `robots.txt` **200**; `/json` allowed. `https://map-international.breezy.hr/json` **200**, array of **1**, Receiving Coordinator, Brunswick, GA. IIX `https://iix-global.breezy.hr/json` **200**, array of **39** (fixture shapes only; not onboarded). No challenge. Raw `raw-html/breezy-cooldown-2026-12-10/`. Redacted fixtures `apps/backend/tests/fixtures/breezy/map-international.json` and `iix-shapes.json`.  
**Growth §7 / build-ahead order (user, 9 Dec 2026):** Ashby → JazzHR → **Breezy**. Do not front-load Paycom / Recruitee / Packard Cornerstone / EDF robots / SmartRecruiters.  
**Base tip when written:** `origin/main` = `6404e273` (PR #467 Last Mile Health Package 4). JazzHR Wave A Done the same day.  
**Hard rules:** honest crawler identity only (`AidJobsBot` + `care@aidjobs.co`); robots and refusals fail closed; no UA spoof, challenge solve, or IP rotate; GET-only; no production probe / Activate / crawl / jobs DB write without a separate named approval.

**User decisions this plan still needs (only these):**
1. **Plan approval** — given 10 December 2026.
2. **Merge approval naming the head** of the plan PR, then later of the reader code PR.
3. **Separate approvals later:** P1 cool-down GETs — given 10 December 2026. Render Live on the reader tip; W-40 Wave A onboard; any Wave B onboard.

---

## 0. Investigation notes (10 December 2026)

### Starting state (Verified)

| Claim | Evidence |
| --- | --- |
| `origin/main` tip `6404e273` after `git fetch origin` | git |
| No Breezy / `breezy.hr` reader in `apps/backend` | repository grep |
| Step F: Breezy **2** orgs (Impact Investment Exchange; Map International), UNjobs benchmark **48**; listing kind **plain page with job links** | `step-f-systems.csv` |
| Survey job-link shape `/p/{hex}-{slug}` | `tools/survey/confirm.py` |
| CA Excel later: Center for Third World Organizing, empty at audit, no Breezy reader | `us-state-ca-excel-prospects-review.csv` |
| Truth survey: Ocean Visions “needs JavaScript”; Rainforest Action Network “no job links seen” | `us-ngo-truth-results.csv` |

### Confirmed employers (cohort)

AidJobsBot via shared `fetch_url`. Tenant `robots.txt` **200** on every sampled host: `User-Agent: *` / `Disallow:` (empty), so `/` and `/json` are **allowed**. No challenge.

| Organisation | Board | Investigate (10 Dec 2026) | Wave |
| --- | --- | --- | --- |
| **Map International** | `https://map-international.breezy.hr/` | HTML **200**, title “Openings at MAP International”, **1** job link (`/p/c189cb7f1cb2-receiving-coordinator`, Brunswick, GA). `/json` **200**, array of **1**, same job. Step F recorded **4** openings; the live board now has **1** | **Wave A canary (recommend)** |
| Impact Investment Exchange | `https://iix-global.breezy.hr/` | HTML **200**, **39** job links. `/json` **200**, array of **39** | Wave B after reader Live |
| Center for Third World Organizing | `https://the-center-for-third-world-organizing.breezy.hr/` | HTML **200**, **0** job links | Wave B only if a later cool-down finds openings |
| Ocean Visions | `https://ocean-visions.breezy.hr/` | HTML **200**, **0** job links; server-rendered `%LABEL_NO_POSITIONS%` | Not a canary while empty. Survey “needs JavaScript” is stale for this GET |
| Rainforest Action Network | `https://rainforest-action-network.breezy.hr/` | HTML **200**, **0** job links | Not a canary while empty |

**Wave A recommendation:** Map International only — step F confirmed INGO, health mission, smallest live board (**1**), honest nonprofit fit. `/json` supplies `location_raw`, which every Breezy row needs for admission. IIX stays Wave B for onboard, and P1 uses one IIX `/json` capture as the fixture for remote, hybrid, contract, and part-time rows.

Raw capture stays gitignored under `raw-html/breezy-investigate-2026-12-10/`. Artefact `docs/architecture/source-survey/breezy-investigate-2026-12-10.csv`.

### Robots posture (AidJobsBot, 10 December 2026)

| URL | Result | Consequence |
| --- | --- | --- |
| `{tenant}.breezy.hr/robots.txt` | **200**; empty `Disallow:` for `*` | Board HTML and `/json` are **allowed** |
| `{tenant}.breezy.hr/` | **200** HTML | Plain page; job links are in the first response |
| `{tenant}.breezy.hr/json` | **200** `application/json` array | Closed catalogue on the same host |

### Path choice (recommendation)

**Build a GET-only JSON listing reader** recognised from `{tenant}.breezy.hr`. `first_request` = `GET https://{tenant}.breezy.hr/json`. Parse the JSON array. One response is the full catalogue (Map International **1** = HTML **1**; IIX **39** = HTML **39**). No pagination observed.

HTML `/` is a usable fallback shape (`li.position` + `/p/{id}-{slug}`), but JSON carries location, employment type, published date, and remote flags that a one-job board needs for admission. Prefer JSON as the Live path while robots allow it.

Rejected: JS/browser crawl. Rejected: treating empty boards as reader failures (empty array / no positions is a complete empty catalogue). Rejected: fetching `www.breezy.hr` (vendor site). Rejected: custom career domains in this reader (Wave A URLs are `{tenant}.breezy.hr`).

### Repository pattern to mirror

| Piece | Pattern |
| --- | --- |
| Closest sibling | **BambooHR** / **Lever**: `source_type` `api` + board URL; `first_request` rewrites to the public JSON catalogue; closed-catalogue completeness |
| Registration | New `BreezyFeedReader` in `api_readers()` **after** `JazzHRFeedReader` and **before** `WorkdayReader`. Wave A `source_type` **`api`**, `careers_url` = board URL |
| Host budget | `budget_group = "breezy"`; `HOST_GROUP_LIMITS["breezy"] = (12, 60.0)` — shared `*.breezy.hr` |
| Admission | `record_class` `api`. Path `/p/{hex}-{slug}` has no numeric segment and no UUID, so `family_key` does not group Breezy links. An `api` row admits only when `deadline` or `location_raw` is present. Supply `location_raw` on every row that has a place name. A row with no place stays without a made-up location and is rejected as `no_qualifying_structured_evidence` |
| Fixtures / tests | Redacted Map International `/json` under `apps/backend/tests/fixtures/breezy/`; redacted IIX snippet for hybrid, remote, contract, and part-time rows. Tests in `test_ats_feed_readers.py` (no network) |

### Field mapping (listing JSON)

| Candidate field | From `/json` |
| --- | --- |
| `title` | `name` |
| `apply_url` | `url` when its host is the same tenant and its path is `/p/{id}-{slug}` (`id` is the job `id`, or `friendly_id` starts with that id). If `url` is missing, construct `https://{tenant}.breezy.hr/p/{friendly_id}` when `friendly_id` is present. Drop a URL that leaves the tenant host |
| `reference` | `id` |
| `location_raw` / `locations` | unique non-empty `locations[].name` values, in listed order, joined with `; `. If that list is empty, use `location.name`. Also set `locations` to that unique name list, matching Lever / Ashby |
| `is_remote` | true when `remote_details.value` is `remote` or `remote-location` on `location` or on any `locations[]` entry. Captured IIX rows include `remote` with `is_remote` false, so the flag follows `remote_details`, not `is_remote` alone. Hybrid (`remote_details.value` = `hybrid`) keeps the place name and leaves `is_remote` unset, even when Breezy sets `is_remote` true. If fully remote and no place name remains, use `Remote` |
| `employment_type` | `type.name` when non-empty (`Full-Time`, `Part-Time`, `Contract`). Storage later copies `employment_type` into `contract_type`; the candidate field is `employment_type` |
| `posted_on` | `published_date` via `iso_day` when parseable |
| `salary_range_text` | `salary` only when it is a non-empty string. Captured Map International and IIX rows have `salary` `""` |
| `description` | unset on listing; existing job-page enrich within caps may fill later |
| Completeness | Use `closed_catalogue_report`. `raw_item_count` is the number of objects in the array. A kept candidate needs `id`, `name`, and a same-tenant apply URL. If any raw object is dropped, the report is incomplete (`kept N of M`). Non-list or invalid JSON → incomplete. Empty array → complete, 0 jobs. Non-object array items count as raw and are dropped, so the listing is incomplete |

Skip is expressed by that completeness rule: a row without `id`, `name`, or a usable same-tenant URL is omitted from candidates and makes the listing incomplete. `department` is not a stored listing field. Fixture redaction keeps listing fields and replaces `streetAddress` and `company.logo_url` when present.

### Board recognition

Host `{tenant}.breezy.hr`; tenant is one DNS label matching `[a-z0-9][a-z0-9-]*`, and is not `www`, `assets-cdn`, `app`, `api`, or `breezy`. Path `/`, empty, `/json`, or a `/p/{id}-{slug}` job page all resolve to that tenant’s `/json`. Reject custom domains in this reader. No employer allowlist for recognition; Wave A onboard list is separate. Stored Wave A `careers_url` is the board root `https://map-international.breezy.hr/`.

### Rejected alternatives

| Alternative | Why rejected |
| --- | --- |
| HTML listing as Live `first_request` | Works, but JSON already allowed and richer; single-job Map International needs location |
| Wait for IIX as Wave A | Prefer Map International for smaller canary and health INGO fit |
| Onboard empty CTWO / Ocean Visions / RAN now | No openings; not a reader proof |
| Custom domain expand in the first reader | Not needed for known `{tenant}.breezy.hr` boards |

---

## 1. Build sequence (after plan approve)

### P1 — Cool-down capture (separate explicit approve before fresh host GETs)

P1 starts only after the plan is merged **and** the user separately approves the cool-down GETs. Plan approval records this sequence; it does not itself authorise fresh host requests.

1. Reconfirm Map International tenant robots under AidJobsBot.
2. GET `https://map-international.breezy.hr/json`; save verbatim under gitignored `raw-html/breezy-cooldown-YYYY-MM-DD/`; commit redacted fixture under `apps/backend/tests/fixtures/breezy/`.
3. One IIX `/json` GET, because the Map International board has one on-site Full-Time row and the tests need hybrid, fully remote, `remote-location`, contract, and part-time shapes. Save that body the same way and commit a redacted snippet fixture. IIX is a fixture source only; it is not onboarded in Wave A.
4. Fail closed on refuse/challenge. Records of the capture go in a docs PR; raw bodies stay gitignored.

### P2 — Reader code PR (new branch from `origin/main` after plan merge)

1. Recognise `{tenant}.breezy.hr`; `first_request` = tenant `/json`.
2. Parse JSON array; construct candidates; closed-catalogue completeness.
3. Register reader; `HOST_GROUP_LIMITS["breezy"] = (12, 60.0)`.
4. Tests, **no network**: recognition of board root, `/json`, and a `/p/{id}-{slug}` URL; rejection of `www`, `assets-cdn`, and a custom domain; Map International fixture → 1 job with title `Receiving Coordinator`, apply URL, `location_raw` `Brunswick, GA`, `employment_type` `Full-Time`, `posted_on` `2026-12-03`; empty array complete with 0 jobs; non-list incomplete; invalid JSON incomplete; a dropped row makes the listing incomplete; hybrid leaves `is_remote` unset; `remote` and `remote-location` set `is_remote`; contract and part-time `employment_type`; off-host apply URL dropped; reader order after JazzHR and before Workday; `HOST_GROUP_LIMITS["breezy"] == (12, 60.0)`.
5. Independent code review; review fixes; open the reader PR; merge only after approval naming the head; user confirms **Render Live**. **No W-40 in P2.**

### P3 — W-40 Wave A (Map International only)

Separate onboard approve after Render Live; signed-in admin; cool-down re-check; Check address → pending → Activate and queue the first crawl → Package 4 `org_focus`. Recommended `org_type` **ingo** (survey: INGO by income; health and relief; confirm on the probe). `source_type` **api**. `careers_url` = `https://map-international.breezy.hr/`. No IIX / CTWO / Ocean Visions / RAN in this onboard. Sign out after. Records PR, then merge approval naming the head. After merge: fast-forward the main folder if incoming commits do not touch local changes; delete the merged branch and any temporary worktree; confirm the survey raw archive is intact.

### P4 — Wave B later

IIX, and CTWO if openings return — each needs its own onboard approve after Live. Empty Ocean Visions / RAN stay off until a later cool-down finds jobs and an onboard approve names them. Recommended IIX `org_type` is **ingo** (step F: NGO, INGO, consultancy or foundation), confirmed at that later onboard.

---

## 2. Out of scope

JazzHR Wave B (Living Goods / TechSoup / BURN); CA discovery waves; DC Pack 2; frontend; production crawl without a named approval; Paycom / Recruitee / Cornerstone / SmartRecruiters; custom Breezy domains.

---

## 3. Approval paste (plan)

> Approve Breezy reader plan `docs/architecture/breezy-reader-plan.md` (JSON `/json` listing reader; Wave A = Map International; HTML listing kept as evidence, not Live `first_request`). Covers cool-down capture sequencing + reader build + independent review + review fixes — not Render Live beyond naming it, not W-40, not production crawl.
