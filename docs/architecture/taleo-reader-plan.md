# Taleo Business Edition listing reader plan (build-ahead)

**Status:** investigate **Done** 10 December 2026. Plan **approved** 10 December 2026 (GET `searchResults` HTML listing reader for `*.tbe.taleo.net`; Wave A = Vital Strategies; page 1 only; a next link stays incomplete). Plan merged as `341f040e` ([PR #475](https://github.com/AidJobs/AidJobs/pull/475) at approved head `f93002a6`). Independent plan review: Approve with changes; all should-fixes taken. **Reader merged** as `4f06c3ab` ([PR #477](https://github.com/AidJobs/AidJobs/pull/477) at approved head `3e0e623c`). Independent code review first asked for changes (a search form whose action names `searchResults` stayed a complete empty catalogue; a stated total smaller than the page-1 card count could stay complete). Both fixed; re-review **Approve**. Render Live confirmed on `4f06c3ab`. **P3 Wave A** Vital Strategies onboarded 11 December 2026: source `4334fdea-e38f-4a9d-b581-aebacec72bb6` / crawl `22ea33b5-68dc-4ac3-af1f-ab294aa28bb9`, 10 found / 10 inserted, listing incomplete while the next link is present. Wave B stays later.  
**Capture (investigate, Verified):** AidJobsBot via shared `fetch_url`. Taleo Business Edition `robots.txt` on `phg`, `tre`, and `lde` answered **404** with the “Come Back Soon” HTML page; RFC 9309 treats that as allowing the listing paths, and `robots_verdict` returned **allowed**. DT Global `robots.txt` **200**, `/careers/` allowed. Listing GETs **200**, no challenge. Raw bodies stay gitignored under `raw-html/taleo-investigate-2026-12-10/`. Artefact `docs/architecture/source-survey/taleo-investigate-2026-12-10.csv`.  
**Growth §7:** after BambooHR, **Taleo** (step F: 8 orgs, 110 UNjobs jobs), then Oracle, then Cornerstone. Paycom, Recruitee, Packard Cornerstone, EDF robots, and SmartRecruiters stay off the front of the queue.  
**Base tip when written:** `origin/main` = `1a33b761` (PR #473 Breezy MAP International records).  
**Hard rules:** honest crawler identity only (`AidJobsBot` + `care@aidjobs.co`); robots and refusals fail closed; no UA spoof, challenge solve, or IP rotate; GET-only; no production probe / Activate / crawl / jobs DB write without a separate named approval.

**User decisions this plan still needs (only these):**
1. **Plan approval** — given 10 December 2026. Covers fixture prep, the reader build, independent review, and review fixes. It does not cover Render Live beyond naming it, W-40, or a production crawl.
2. **Merge approval naming the head** of the plan PR, then later of the reader code PR.
3. **Separate approvals later:** Render Live on the reader tip; W-40 Wave A onboard; any Wave B onboard.

---

## 0. Investigation notes (10 December 2026)

### Starting state (Verified)

| Claim | Evidence |
| --- | --- |
| `origin/main` tip `1a33b761` | git |
| No Taleo reader in `apps/backend` | repository grep |
| Step F: Taleo **8** orgs, UNjobs benchmark **110**; plain page with job links **3** | `step-f-systems.csv` |
| Listing query needs `org` and `cws` | `tools/survey/confirm.py` `LISTING_PARAMS`; `step-f-decisions.csv` |
| Survey job-link shape `viewRequisition` | `tools/survey/confirm.py` |

### Recorded boards

| Organisation | Recorded address | Survey kind | This investigate |
| --- | --- | --- | --- |
| CARE | `https://phg.tbe.taleo.net/phg02/ats/careers/v2/jobSearch` | plain page, 1 job | Fetched. See live table |
| Canadian Red Cross | `https://tre.tbe.taleo.net/tre01/ats/careers/v2/searchResults` | plain page, 2 jobs | Fetched |
| Vital Strategies | `https://phg.tbe.taleo.net/phg01/ats/careers/v2/searchResults` | plain page, 2 jobs | Fetched |
| DT Global | `https://dt-global.com/careers/` | links to `lde.tbe.taleo.net` | Careers page still links to Taleo; listing fetched |
| Conservation International | `https://phh.tbe.taleo.net/phh04/ats/careers/v2/jobSearch` | no job links seen | Records only; not fetched |
| International Executive Service Corps | `https://phg.tbe.taleo.net/phg01/ats/careers/v2/jobSearch?org=IESCORG&cws=39` | no job links seen | Records only; not fetched |
| Asian Development Bank | `https://adb.taleo.net/smartorg/smartorg/common/toc.jsf` | needs JavaScript | Records only; enterprise Taleo, out of this reader |
| DAI Global | `https://phf.tbe.taleo.net/errorpages/page_not_found_404.html.en` | error page | Records only; not a canary |
| Freedom House | `https://phe.tbe.taleo.net/phe01/ats/careers/v2/jobSearch` | later US discover link | Records only; not fetched |

### Live boards (AidJobsBot, 10 December 2026)

| Organisation | Listing GET | Page 1 | Wave |
| --- | --- | --- | --- |
| **Vital Strategies** | `…/phg01/ats/careers/v2/searchResults?org=VITASTRA&cws=37` | **200**, **10** `viewJobLink` jobs. First card: Deputy Director, Content & Digital Marketing, United States, New York, NY. `jscroll-next` present | **Wave A canary (recommend)** |
| CARE | `jobSearch?org=CAREUSA&cws=52` **200** is the search form. The one `viewRequisition` link is a talent-community prompt (`rid=4712`). `searchResults?org=CAREUSA&cws=52` **200**, **10** jobs, next link present. Includes `GENERAL APPLICATION` | Wave B |
| Canadian Red Cross | `searchResults?org=CRCS&cws=76` **200**, title “Centre de carrières”, **10** jobs, next link present | Wave B |
| DT Global | Careers **200**, one link `https://lde.tbe.taleo.net/lde01/ats/careers/v2/searchResults?org=URSAUS&cws=39` (the page writes `&` as `&#038;`). Listing **200** after one redirect, **10** jobs, next link present | Wave B. Onboard URL is the Taleo listing, not the careers page |

Survey counts are stale: each live listing now shows **10** jobs on the first page, and each has a next link, so the open catalogue is larger than 10. The totals callout states Positions Matched **20** for Vital Strategies, **16** for CARE, **36** for DT Global, and Postes correspondants **44** for Canadian Red Cross.

### Pagination evidence

The first `searchResults` GET returns the first 10 jobs in the HTML. The next link is a relative `searchResults?next&rowFrom=10&…&currentTime=…` without `org` or `cws`.

| Request | Result |
| --- | --- |
| Vital Strategies next URL as written | **500**, “Cannot determine organization for : null” |
| Same next URL with `org=VITASTRA&cws=37` added, no cookie jar | **200**, body is one newline, **0** jobs |

Later pages are not readable with the shared GET policy as tried. The first reader reads page 1 only. A listing with `a.jscroll-next` stays incomplete (`pager not followed`). A later page walk needs its own approved capture that shows a GET returning the next jobs.

### Robots posture

| URL | Result | Consequence |
| --- | --- | --- |
| `https://phg.tbe.taleo.net/robots.txt` | **404** HTML | Listing paths **allowed** |
| `https://tre.tbe.taleo.net/robots.txt` | **404** HTML | Listing paths **allowed** |
| `https://lde.tbe.taleo.net/robots.txt` | **404** HTML | Listing paths **allowed** |
| `https://dt-global.com/robots.txt` | **200**; `Disallow: /wp-admin/` | `/careers/` **allowed** |

A later **401**, **403**, **429**, unreachable robots, or a challenge still fails closed.

### Path choice (recommendation)

**Build a GET-only HTML listing reader** for Taleo Business Edition career centres on `{pod}.tbe.taleo.net`.

`first_request` is the `searchResults` GET with the source’s `org` and `cws`. A `jobSearch` address with those parameters is rewritten to `searchResults` on the same host and path prefix. If `org` or `cws` is missing, the reader does not claim the source.

Parse `h4.oracletaleocwsv2-head-title a.viewJobLink` rows. Resolve a relative href against the listing URL. Keep a row only when the link stays on the same host and its path contains `viewRequisition`. Ignore `applyRequisition` links. A `jobSearch` body that is still the search form is not a listing: `read()` returns incomplete and does not treat it as an empty catalogue.

Rejected: JavaScript or a browser crawl. Rejected: POST of the search form (GET of `searchResults` already returns the jobs). Rejected: following `jscroll-next` until a capture shows the next jobs. Rejected: enterprise `{tenant}.taleo.net` careersection pages, including Asian Development Bank. Rejected: treating the CARE `jobSearch` talent-community link as the catalogue. Rejected: using `https://dt-global.com/careers/` as the stored listing URL.

### Repository pattern to mirror

| Piece | Pattern |
| --- | --- |
| Closest sibling | **JazzHR**: HTML board registered as an API-style reader, `source_type` `api`, board URL kept |
| Registration | New `TaleoListingReader`, `name` `taleo-listing`, in `api_readers()` **after** `BreezyFeedReader` and **before** `WorkdayReader`. `source_types = frozenset({"api", "json"})`. `record_class = "api"`. Each candidate sets `record_class` to `api`. Wave A `source_type` **`api`**. Update the exact `api_readers()` order assertions in `tests/test_feed_readers.py` and `tests/test_ats_feed_readers.py` |
| Host budget | `budget_group = "taleo"`; `HOST_GROUP_LIMITS["taleo"] = (12, 60.0)` — shared `*.tbe.taleo.net` |
| Admission | `record_class` `api`. An `api` row admits when `deadline` or `location_raw` is present. Supply `location_raw` from the card’s location column |
| Fixtures / tests | Redacted page-1 HTML for Vital Strategies, plus short CARE, Canadian Red Cross, and DT Global snippets that keep the Sort by option labels and the cards. Replace `TBE_OBJ.CSRF.tokenValue` and any cookie or session value with a fixed placeholder. Tests with no network |

### Field mapping (listing HTML)

Sort labels name the card columns. Title is column 0. The `div[tabindex="0"]` values inside `.oracletaleocwsv2-head-title`’s parent, in order, are columns 1 onward.

| Board labels seen | Location column |
| --- | --- |
| Title, Location, Division, Employee Status | Location |
| Title, Department, Work Location, Search Country | Work Location |
| Titre, Province/Territoire, Lieu, Catégorie d’emploi | Lieu; if Lieu is empty, Province/Territoire |
| Position Title, Job Code, Work Location | Work Location |

| Candidate field | From HTML |
| --- | --- |
| `title` | `a.viewJobLink` text, HTML-unescaped |
| `apply_url` | `viewRequisition` URL on the same host, with `org`, `cws`, and `rid`. Join a relative href to the listing URL before that check |
| `reference` | `rid` |
| `location_raw` | HTML-unescaped text of the location column named above. If the sort labels are missing, or the location label is not one of those named above, leave `location_raw` unset. Do not fall back to the first card field. Do not append Search Country to the work location |
| `locations` | The same place text as a one-item list when `location_raw` is set |
| `is_remote` | Set true only when Search Country is `Remote Location`. Leave it unset otherwise. Keep the work location when it names a place |
| `employment_type` | Left unset. `Regular Employee` is not a contract type |
| `posted_on` / `deadline` / `description` | Unset on the listing |
| Rows left out | A title that equals `GENERAL APPLICATION`, ignoring case. This is a talent-pool row. Leaving it out does not by itself make the listing incomplete |
| Completeness | Read the stated total from `.oracletaleocwsv2-panel-number` beside Positions Matched or Postes correspondants. `a.jscroll-next` present: incomplete, `pager not followed`, expected set to the stated total when present. Stated total greater than the page-1 card count: incomplete, even when no next link is present. Page 1 parsed, no next link, and the stated total absent or equal to the page-1 card count: complete. Count page-1 cards before omitting `GENERAL APPLICATION`. No career-centre marks, a search-form body, or unreadable HTML: incomplete. Zero job rows, no next link, and a stated total of 0 or absent on a `searchResults` page: complete empty catalogue |

### Board recognition

Host is one label plus `.tbe.taleo.net`, matching `[a-z0-9]+\.tbe\.taleo\.net`, and the label does not start with `static`. Path contains `/ats/careers/v2/jobSearch` or `/ats/careers/v2/searchResults`. Query must include `org` and `cws`. Decode HTML entities in a stored or linked URL before the request. Reject `tbe.taleo.net` itself, static hosts `static*.tbe.taleo.net`, and `{tenant}.taleo.net` careersection addresses. No employer allowlist for recognition. Wave A onboard list is separate.

Stored Wave A `careers_url`: `https://phg.tbe.taleo.net/phg01/ats/careers/v2/searchResults?org=VITASTRA&cws=37`.

### Rejected alternatives

| Alternative | Why rejected |
| --- | --- |
| CARE as Wave A | Humanitarian fit is strong, but the board mixes a general-application row and the search form is a separate page. Vital Strategies is the health INGO with a direct `searchResults` listing and an explicit Location column |
| Follow the next link in the first reader | The bare next URL returns 500; the same URL with `org` and `cws` returns an empty body |
| Enterprise Taleo careersection in this reader | Different product; ADB needs JavaScript |
| Onboard Conservation International, IESC, or DAI now | No live listing evidence in this investigate; DAI’s recorded address is an error page |

---

## 1. Build sequence (after plan approve)

### P1 — Fixtures from this capture

This investigate already captured the listing pages. After the plan is merged, P1 writes redacted fixtures from those bodies. No fresh host GET is part of P1. A later W-40 still starts with its own cool-down re-check, under that onboard approval.

1. Save redacted Vital Strategies page-1 HTML under `apps/backend/tests/fixtures/taleo/`.
2. Save short redacted card snippets for CARE, Canadian Red Cross, and DT Global so each location-column layout is covered.
3. Keep raw bodies gitignored. Records of the fixtures go with the reader PR.

### P2 — Reader code PR (new branch from `origin/main` after plan merge)

1. Recognise Business Edition `jobSearch` and `searchResults` URLs; `first_request` is the `searchResults` GET with `org` and `cws`.
2. Parse page-1 cards; map fields as above; mark a next link incomplete.
3. Register the reader; `HOST_GROUP_LIMITS["taleo"] = (12, 60.0)`.
4. Tests, **no network**: recognition of `searchResults` and rewrite of `jobSearch`; rejection of a missing `org` or `cws`, a static host, and an enterprise `taleo.net` address; Vital Strategies fixture yields the page-1 titles with `location_raw`; CARE snippet uses Work Location; Canadian Red Cross snippet uses Lieu and unescapes `Montréal`; DT Global snippet uses Work Location and does not use the job code; missing location labels leave `location_raw` unset; `GENERAL APPLICATION` is omitted; `Remote Location` sets `is_remote`; Search Country is not appended to the work location; a next link makes the listing incomplete; a stated total greater than the page-1 card count makes the listing incomplete; a `jobSearch` form body is incomplete; no next link, parsed rows, and a matching or absent total is complete; reader order after Breezy and before Workday; `HOST_GROUP_LIMITS["taleo"] == (12, 60.0)`.
5. Independent code review; review fixes; open the reader PR; merge only after approval naming the head; user confirms **Render Live**. **No W-40 in P2.**

### P3 — W-40 Wave A (Vital Strategies only)

Separate onboard approve after Render Live; signed-in admin; cool-down re-check; Check address → pending → Activate and queue the first crawl → Package 4 `org_focus`. Recommended `org_type` **ingo** (survey: INGO member or funder by income; health). `source_type` **api**. `careers_url` = `https://phg.tbe.taleo.net/phg01/ats/careers/v2/searchResults?org=VITASTRA&cws=37`. Expect page 1 to admit rows that have a location, and expect the crawl to stay incomplete while the next link is present. No CARE / Canadian Red Cross / DT Global in this onboard. Sign out after. Records PR, then merge approval naming the head. After merge: fast-forward the main folder if incoming commits do not touch local changes; delete the merged branch and any temporary worktree; confirm the survey raw archive is intact.

### P4 — Wave B later

CARE, Canadian Red Cross, and DT Global — each needs its own onboard approve after Live. Recommended `org_type`: CARE **ingo**, Canadian Red Cross **ingo**, DT Global **ingo** (survey group: NGO, INGO, consultancy or foundation), each confirmed at that later onboard. DT Global `careers_url` is the Taleo listing `https://lde.tbe.taleo.net/lde01/ats/careers/v2/searchResults?org=URSAUS&cws=39`. Conservation International and IESC stay later, and only after a cool-down finds job links. Freedom House stays later. ADB stays out while the board needs JavaScript. DAI stays out while the recorded address is an error page.

---

## 2. Out of scope

Oracle Recruiting Cloud; Cornerstone; JazzHR Wave B; Breezy Wave B; CA discovery waves; DC Pack 2; frontend; production crawl without a named approval; Paycom / Recruitee / SmartRecruiters; enterprise Taleo careersection; cookie or session handling for later pages.

---

## 3. Approval paste (plan)

> Approve Taleo reader plan `docs/architecture/taleo-reader-plan.md` (GET `searchResults` HTML listing reader for `*.tbe.taleo.net`; Wave A = Vital Strategies; page 1 only; a next link stays incomplete). Covers fixture prep from this capture + reader build + independent review + review fixes — not Render Live beyond naming it, not W-40, not production crawl.
