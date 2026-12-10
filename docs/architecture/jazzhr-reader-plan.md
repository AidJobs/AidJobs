# JazzHR listing reader plan (build-ahead)

**Status:** plan **approved** ([PR #453](https://github.com/AidJobs/AidJobs/pull/453) `9982e298`); **P1 cool-down Done** 10 December 2026 ([PR #457](https://github.com/AidJobs/AidJobs/pull/457) `f80593f7` at approved head `256965bb`). **P2 reader Done** 10 December 2026 ([PR #460](https://github.com/AidJobs/AidJobs/pull/460) `a3e5247e` at approved head `059f8909`). **Render Live** confirmed on `a3e5247e`. **P3 W-40 Last Mile Health Done** 10 December 2026: source `9597270c-f038-4623-9fea-91828bc6ec2d` / crawl `1b175d03-8378-4413-a441-d18ffa092547`, 11/11 listing complete. **Next:** Breezy reader. Wave B (Living Goods / TechSoup / BURN) stays later and needs its own onboard approve.  
**Capture (P1, Verified):** AidJobsBot via shared `fetch_url`. `applytojob.com/robots.txt` **200** (final `www.jazzhr.com/robots.txt`; `Allow: /`; Disallow `/studio/`, `/api/`). Tenant `lastmilehealth.applytojob.com/robots.txt` **200**; `/apply` **allowed**. Board `https://lastmilehealth.applytojob.com/apply` **200**, title “Last Mile Health - Career Page”, **11** job-detail links (`/apply/{id}/{slug}`); `li.list-group-item` + location; no challenge. Raw `raw-html/jazzhr-cooldown-2026-12-10/`. No XML/BURN in this approve.  
**Growth §7 / build-ahead order (user, 9 Dec 2026):** Ashby → **JazzHR** → Breezy. Do not front-load Paycom / Recruitee / Packard Cornerstone / EDF robots / SmartRecruiters.  
**Base tip when written:** `origin/main` = `9377de20` (PR #451 CA wave 4 Package 4). Ashby reader Live confirmed on `60b75425` (PR #449); Agency Fund W-40 Done the same day.  
**Hard rules:** honest crawler identity only (`AidJobsBot` + `care@aidjobs.co`); robots and refusals fail closed; no UA spoof, challenge solve, or IP rotate; GET-only; no production probe / Activate / crawl / jobs DB write without a separate named approval.

**User decisions this plan still needs (only these):**
1. **Merge approval naming the head** of the reader code PR (after build + independent review).
2. **Separate approvals later:** Render Live on the reader tip; W-40 Wave A onboard; any Wave B (Living Goods / TechSoup / BURN) onboard.

---

## 0. Investigation notes (9 December 2026)

### Starting state (Verified)

| Claim | Evidence |
| --- | --- |
| `origin/main` tip `9377de20` after `git fetch origin main` | git |
| No JazzHR / `applytojob` reader in `apps/backend` | repository grep |
| Survey `jazz_feed()` appends `.xml` to the apply URL | `tools/survey/us_state_ca100.py` |
| Step F: JazzHR **2** orgs (BURN Manufacturing; Last Mile Health), UNjobs benchmark **41** | `step-f-systems.csv` |
| CA wave 4 hold: Living Goods / TechSoup JazzHR apply **200** with job links; XML **404** | `ca-discovery-wave4-plan.md`; cool-down CSV |
| P0b class `jazzhr` is in the “easy” ceiling with ready_now + BambooHR | `us-state-coverage-strategy.md` / P0b |

### Confirmed employers (cohort)

| Organisation | Board | Investigate (AidJobsBot) | Wave |
| --- | --- | --- | --- |
| **Last Mile Health** | `https://lastmilehealth.applytojob.com/apply` | board **200**, **11** job-detail links; `…/apply.xml` **404** | **Wave A canary (recommend)** |
| BURN Manufacturing | `https://burnmanufacturing.applytojob.com/apply` | board **200**, **38** job-detail links; `…/apply.xml` **404** | Wave B / fixture diversity (step F; manufacturing-leaning) |
| Living Goods (CA) | `https://livinggoods.applytojob.com/apply/` | board **200**, **7** job links; XML **404** | Wave B after reader Live (CA scoreboard) |
| TechSoup Global (CA) | `https://techsoup.applytojob.com/apply` | board **200**, **1** job link; XML **404** | Wave B after reader Live |

**Wave A recommendation:** Last Mile Health only — step F confirmed NGO/health, smaller board (11), honest nonprofit fit for AidJobs. BURN stays Wave B unless a second fixture is needed for pagination/edge cases during capture.

### Robots posture (AidJobsBot, 9 December 2026)

| URL | Result | Consequence |
| --- | --- | --- |
| `https://applytojob.com/robots.txt` | **200**; `Allow: /`; `Disallow: /studio/`, `/api/`, `/404`, `/500` | Public apply boards are **allowed** |
| Tenant `{org}.applytojob.com/robots.txt` (sampled) | Fetched under shared policy; `/apply` path **allowed** for all four | Listing GET allowed |
| `…/apply.xml` (survey `jazz_feed`) | **404** on all four | Survey XML heuristic is **not** a Live feed |
| `…/portal/shared/xml` (Last Mile) | **200** but **redirects to `www.jazzhr.com` marketing HTML** (~128 KiB) | Not a job catalogue; do not Live-fetch as XML |

### Path choice (recommendation)

**Build a GET-only HTML listing reader** recognised from `{tenant}.applytojob.com/apply` (optional trailing slash). Parse same-tenant job links of the form `/apply/{id}/{slug}`; fill `title` from link text / card heading when present, else from slug; `apply_url` = absolute job URL; `location_raw` when clearly labelled on the card.

**Do not** register Live `first_request` to `*.xml` or `portal/shared/xml` until a cool-down proves a real XML catalogue (today: 404 or marketing redirect). Update survey `jazz_feed` / P0b verify in a **follow-on** so CA discovery stops treating `apply.xml` as the request plan (optional small PR; not required to ship the reader).

Rejected: treating marketing `www.jazzhr.com` HTML as a feed. Rejected: JS/browser crawl. Rejected: hitting Disallow `/api/`.

### Repository pattern to mirror

| Piece | Pattern |
| --- | --- |
| Closest sibling | **Jobvite** / **iCIMS**: GET-only HTML `_WalkReader`, host/tenant recognition, fixtures from cool-down, **no W-40 in reader PR** |
| Registration | New `JazzHRFeedReader` (or `JazzHRListingReader`) in `api_readers()` **or** `html_readers()` — **recommend `api_readers()` with `source_type=api` + board URL** only if probe classifies cleanly; else `html_readers()` after Jobvite / before General. Capture decides final class; prefer consistency with BambooHR/Ashby (**api + board URL**) if the listing is a closed catalogue of same-host job URLs |
| Host budget | `budget_group = "jazzhr"`; `HOST_GROUP_LIMITS["jazzhr"] = (12, 60.0)` — shared `*.applytojob.com` |
| Completeness | One `/apply` page listing all job links → **closed catalogue complete** when every on-page job link became a candidate; incomplete if next/paging marks appear without a walked page |
| Fixtures / tests | Verbatim Last Mile Health HTML under `tests/fixtures/jazzhr/`; tests in `test_ats_feed_readers.py` or `test_jazzhr.py` (no network) |

### Field mapping (listing)

| Candidate field | From HTML |
| --- | --- |
| `title` | Card / link accessible name; fallback slug humanised |
| `apply_url` | `https://{tenant}.applytojob.com/apply/{id}/{slug}` |
| `reference` | `{id}` path segment |
| `location_raw` / `locations` | Card location text when present |
| `posted_on` / `description` | unset on listing (job-page enrich within caps later) |
| Completeness | Closed catalogue when all job-detail links parsed |

### Board recognition

Host `{tenant}.applytojob.com`; path starts with `/apply`. Reject empty tenant, `www`, marketing hosts. No employer allowlist required for recognition; Wave A onboard list is separate.

### Rejected alternatives

| Alternative | Why rejected |
| --- | --- |
| Live XML via survey `jazz_feed` (`/apply.xml`) | **404** on all four cool-down boards |
| Live `portal/shared/xml` | Redirects to JazzHR marketing site |
| Wait for Living Goods Excel path before building reader | Build-ahead: ship reader first; CA onboard is ops-only later |
| Wave A = BURN Manufacturing | Prefer Last Mile Health for nonprofit fit; BURN remains Wave B |

---

## 1. Build sequence (after plan approve)

### P1 — Cool-down capture (separate explicit approve before fresh host GETs)

1. Reconfirm `applytojob.com` + Last Mile tenant robots under AidJobsBot.
2. GET Last Mile `/apply`; save verbatim under gitignored `raw-html/jazzhr-cooldown-YYYY-MM-DD/`; commit redacted fixture under `apps/backend/tests/fixtures/jazzhr/`.
3. Optional: one BURN GET for a second fixture if Last Mile HTML lacks edge cases (paging / empty location).
4. Fail closed on refuse/challenge.

### P2 — Reader code PR (new branch from `origin/main` after plan merge)

1. Recognise `{tenant}.applytojob.com/apply`; `first_request` = that board URL (HTML GET).
2. Parse job-detail links; construct candidates; closed-catalogue completeness.
3. Register reader; `HOST_GROUP_LIMITS["jazzhr"] = (12, 60.0)`.
4. Tests: recognition, Last Mile fixture → N jobs, sample title/URL, completeness, order, **no network**.
5. Independent code review; merge naming head; user confirms **Render Live**. **No W-40 in P2.**

### P3 — W-40 Wave A (Last Mile Health only)

Separate onboard approve after Render Live; signed-in admin; Package 4 `org_focus`; `org_type` ingo (confirm at onboard); `source_type` api or html per reader registration; `careers_url` = board URL; sign out after.

### P4 — Wave B later

Living Goods, TechSoup (CA), BURN — each needs its own onboard approve after Live. Optional survey `jazz_feed` honesty fix.

---

## 2. Out of scope

Ashby Agency Fund W-40 (parallel ops in this chat when approved); Breezy reader (next build-ahead after JazzHR Live); CA discovery waves; frontend; production crawl without a named approval; Paycom / Recruitee / Cornerstone / SmartRecruiters.

---

## 3. Approval paste (plan)

> Approve JazzHR reader plan `docs/architecture/jazzhr-reader-plan.md` (HTML `/apply` listing reader; Wave A = Last Mile Health; XML survey path rejected). Covers cool-down capture sequencing + reader build + independent review + review fixes — not Render Live beyond naming it, not W-40, not production crawl.
