# Oracle Recruiting Cloud listing reader plan (build-ahead)

**Status:** investigate **Done** 11 December 2026. Plan **approved** 11 December 2026 (GET Candidate Experience listing reader for `*.fa.*.oraclecloud.com` and `*.fa.ocs.oraclecloud.com`; site number from `data-sitenumber`; requisition pages of 25; detail GET for the advert; Wave A = AGRA). Plan merged as `2e44a8db` ([PR #479](https://github.com/AidJobs/AidJobs/pull/479) at approved head `d807336c`). Independent plan review: Request changes; all must-fixes and should-fixes taken. **Reader merged** as `66c0cc90` ([PR #481](https://github.com/AidJobs/AidJobs/pull/481) at approved head `de005f09`). Independent code review first asked for changes; the probe stop, `fetch=None` stop, detail refusal, and fixture redaction fixes were taken; re-review **Approve**. Render Live confirmed on `66c0cc90`. **P3 Wave A** AGRA onboarded 11 December 2026: source `3b053969-f4a4-4399-9d77-c07c883b58f7` / crawl `6dc7bacc-5178-4409-9605-5fb9fcbb1a20`, 1 found / 1 inserted, listing complete. Wave B stays later.  
**Capture (investigate, Verified):** AidJobsBot via shared `fetch_url`. Raw bodies stay gitignored under `raw-html/oracle-investigate-2026-12-11/`. Artefact `docs/architecture/source-survey/oracle-investigate-2026-12-11.csv`.  
**Growth §7:** after Taleo, **Oracle Recruiting Cloud** (step F: 4 orgs, 99 UNjobs jobs), then Cornerstone. Paycom, Recruitee, Packard Cornerstone, EDF robots, and SmartRecruiters stay off the front of the queue.  
**Base tip when written:** `origin/main` = `929cd5c1` (PR #478 Taleo Vital Strategies records).  
**Hard rules:** honest crawler identity only (`AidJobsBot` + `care@aidjobs.co`); robots and refusals fail closed; no UA spoof, challenge solve, or IP rotate; GET-only; no production probe / Activate / crawl / jobs DB write without a separate named approval. Any non-GET method to an Oracle site needs its own decision (contract §9).

**User decisions this plan still needs (only these):**
1. **Plan approval** — given 11 December 2026. Covers fixture prep from this capture, the reader build, independent review, and review fixes. It does not cover Render Live beyond naming it, W-40, or a production crawl.
2. **Merge approval naming the head** of the plan PR, then later of the reader code PR.
3. **Separate approvals later:** Render Live on the reader tip; W-40 Wave A onboard; any Wave B onboard.

---

## 0. Investigation notes (11 December 2026)

### Starting state (Verified)

| Claim | Evidence |
| --- | --- |
| `origin/main` tip `929cd5c1` | git |
| No Oracle Recruiting Cloud reader in `apps/backend` | repository grep |
| Step F: Oracle **4** orgs, UNjobs benchmark **99**; links to its listing **2**; needs JavaScript **2** | `step-f-systems.csv` |
| Hosts seen: `*.fa.*.oraclecloud.com` and `*.fa.ocs.oraclecloud.com` | step F records and this capture |
| Listing HTML is a Candidate Experience shell | this capture |

### Recorded boards

| Organisation | Recorded address | Survey kind | This investigate |
| --- | --- | --- | --- |
| Norwegian Refugee Council | `https://www.nrc.no/careers` | links to `ekum.fa.em2.oraclecloud.com` | Fetched. See live table |
| Qatar Foundation | `https://fa-eolw-saasfaprod1.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX/jobs` | needs JavaScript | Fetched |
| Abt Associates | `https://www.abtglobal.com/careers` | links to `egpy.fa.us2.oraclecloud.com` | Fetched |
| Alliance for a Green Revolution for Africa | `https://ekjd.fa.em2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX/jobs` | needs JavaScript | Fetched |
| Norwegian Refugee Council USA | same NRC careers URL | DC skip, same board | Records only; not fetched again |
| Cedars-Sinai Medical Care Foundation | `https://careers.cshs.org/search-jobs` | product_unfit | Records only; not fetched |
| UNDP | `estm.fa.em2.oraclecloud.com` job URL in a search result | not a step F board | Records only; not fetched |
| DT Institute | `efzu.fa.em2.oraclecloud.com` site URL in a search result | not a step F board | Records only; not fetched |

### Live boards (AidJobsBot, 11 December 2026)

| Organisation | Listing | Jobs read | Wave |
| --- | --- | --- | --- |
| **AGRA** | `…/sites/CX/jobs` **200**, shell title “AGRA - Candidate Experience site”, `data-sitenumber="CX"`. Requisition GET **200**, **1** job, stated total **1**: Finance Intern, Kenya | **1** of **1** | **Wave A canary (recommend)** |
| Norwegian Refugee Council | Careers **200**, link `…/sites/CX_2019`. Followed listing **200**, title “NRC NORCAP Careers”, `data-sitenumber="CX_2019"`. Requisition GET offset 0 **25** jobs; offset 25 **11** jobs; **36** unique; stated total **36**. One detail GET for Id `22044` returned the advert | **36** of **36** | Wave B. Onboard URL is the Oracle listing, not `https://www.nrc.no/careers` |
| Abt Associates | Careers **200**, links use site path `JoinAbt`. Listing redirected to `…/sites/JoinAbt/jobs`, title “Abt Global”, `data-sitenumber="CX_3001"`. Requisition GET **25** jobs; offset 25 returned **0**; stated total **25** | **25** of **25** | Wave B. Onboard URL is the Oracle listing, not `https://www.abtglobal.com/careers` |
| Qatar Foundation | Listing **200**, title “QF”, `data-sitenumber="CX"`. Requisition GET **20** jobs, stated total **20** | **20** of **20** | Wave B |

No challenge on any fetched page. The listing HTML has no job links. A GET of the host root taken from `data-apibaseurl` (`https://host:443`) is not a listing; that fetch was refused by robots handling of `/` and is not a listing refusal.

The Candidate Experience script `https://static.oracle.com/cdn/fa/oj-hcm-ce/2607.26.262300322/js/main-minimal.js` was requested after `static.oracle.com/robots.txt` answered **404** (allowed). The body exceeded the fetch size limit, so it was not stored. The public requisition GET is the listing evidence; the script is not needed.

### Listing JSON

`GET /hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true&expand=requisitionList.secondaryLocations,flexFieldsFacet.values&finder=findReqs;siteNumber={siteNumber},facetsList=LOCATIONS;WORK_LOCATIONS;WORKPLACE_TYPES;TITLES;CATEGORIES;ORGANIZATIONS;POSTING_DATES;FLEX_FIELDS,limit=25,sortBy=POSTING_DATES_DESC,offset={n}`

The site number comes from `data-sitenumber` on the listing HTML. Abt’s path segment is `JoinAbt` and its site number is `CX_3001`, so the path segment is not the site number.

Each answer has one wrapper item. Jobs are `items[0].requisitionList`. The wrapper has no `Title`. Read `TotalJobsCount`, `Limit`, and `Offset` from that same wrapper item. `TotalJobsCount` is the stated total. The item’s `Limit` is 25 and its `Offset` matches the requested offset. Collection `count` is 1, collection `limit` is 200, collection `offset` stayed 0, and collection `hasMore` was **false** even when NRC still had 11 jobs left. Ignore collection `count`, `limit`, `offset`, `hasMore`, and `links`. Do not request a `links[].href`. Paging follows `TotalJobsCount` and the item offset, not collection `hasMore`.

Listing rows carry `Id`, `Title`, `PrimaryLocation`, `PrimaryLocationCountry`, `PostedDate`, `WorkplaceType`, `ShortDescriptionStr`, and `secondaryLocations` (`Name`). `PostingEndDate`, `ContractType`, and the long description fields were empty on the listing. `WorkplaceType` values seen are `On-site`, `Remote`, and empty.

### Job detail GET

`GET /hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails?expand=all&onlyData=true&finder=ById;Id="{Id}",siteNumber={siteNumber}`

NRC Id `22044` returned **200**. `ExternalDescriptionStr` is the advert HTML. `ExternalResponsibilitiesStr` and `ExternalQualificationsStr` were present. `ExternalPostedEndDate` was `2026-12-31T21:55:00+00:00`. `JobSchedule` was `Full time`. `ContentLocale` was `en`. `ExternalContactEmail`, `ExternalContactName`, and `HiringManager` were empty on this row; a fixture still drops those keys, and also drops `MediaThumbURL`.

The job page `…/sites/CX_2019/job/22044` returned **200** HTML that includes the title and no job body. The detail GET is the advert source. No captured requisition or detail URL redirected.

### Robots posture

| URL | Result | Consequence |
| --- | --- | --- |
| `https://www.nrc.no/robots.txt` | **200**; `Disallow:/episerver/`; `Crawl-delay: 20` | `/careers` **allowed** |
| `https://www.abtglobal.com/robots.txt` | **200**; `/careers` not disallowed | `/careers` **allowed** |
| `https://ekum.fa.em2.oraclecloud.com/robots.txt` | **404** | Listing, requisition, and detail paths **allowed** |
| `https://egpy.fa.us2.oraclecloud.com/robots.txt` | **404** | Same |
| `https://fa-eolw-saasfaprod1.fa.ocs.oraclecloud.com/robots.txt` | **404** | Same |
| `https://ekjd.fa.em2.oraclecloud.com/robots.txt` | **404** | Same |
| `https://static.oracle.com/robots.txt` | **404** | Script path **allowed**; body not stored because it exceeded the size limit |

A later **401**, **403**, **429**, unreachable robots, or a challenge still fails closed.

### Path choice (recommendation)

**Build a GET-only reader** for Oracle Candidate Experience listings on `*.fa.*.oraclecloud.com` and `*.fa.ocs.oraclecloud.com`.

`first_request` is `Request(listing_url)` with `accept` left unset, matching the HTML capture. A stored Candidate Experience URL is rewritten to `https://{host}/hcmUI/CandidateExperience/{lang}/sites/{sitePath}/jobs`, keeping the host, the language segment, and the site path segment, with no query and no fragment.

`read()` takes `data-sitenumber` and `data-apibaseurl` from the HTML. After `data-sitenumber` matches `[A-Za-z0-9_]+` and every `Id` matches `[0-9]+`, build these URLs by substitution, not with form-encoding. Leave `;` and `,` as written. Percent-encode the detail quotes as `%22`.

`https://{listing-host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true&expand=requisitionList.secondaryLocations,flexFieldsFacet.values&finder=findReqs;siteNumber={siteNumber},facetsList=LOCATIONS;WORK_LOCATIONS;WORKPLACE_TYPES;TITLES;CATEGORIES;ORGANIZATIONS;POSTING_DATES;FLEX_FIELDS,limit=25,sortBy=POSTING_DATES_DESC,offset={offset}`

`https://{listing-host}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails?expand=all&onlyData=true&finder=ById;Id=%22{Id}%22,siteNumber={siteNumber}`

Parse `data-apibaseurl` with a URL parser. Require `https`, no userinfo, port absent or 443, and a hostname equal to the listing hostname, compared case-insensitively. Then discard the attribute and request `https://{listing-host}/...` as above. Any other API base, or a missing `data-sitenumber`, leaves the listing incomplete with stop `unreadable listing`. Do not request the host root, a favicon, `ce-custom.js`, or `static.oracle.com`.

Requisition and detail `Request`s set `accept="application/json"`. The API crawler sends `Accept` only when `request.accept` is set.

Read jobs only from `items[0].requisitionList`. Read `TotalJobsCount`, `Limit`, and `Offset` from that same wrapper item. Ignore collection `count`, `limit`, `offset`, `hasMore`, and `links`. Do not request a `links[].href`. The listing GET stays on `/hcmRestApi/resources/latest/recruitingCEJobRequisitions`. The detail GET stays on `/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails`.

Start at offset 0. Advance the offset by 25. A page with fewer than 25 rows is the last page. If the unique `Id` count then equals `TotalJobsCount`, that short page is not a failure (AGRA 1, Qatar 20, NRC’s second page 11). If the unique count is still below `TotalJobsCount`, stop, do not request the next offset, and mark the listing incomplete with stop `pager short`. An empty page while the unique count is still below the total is the same stop. Once the unique count equals the total, do not request another offset (Abt’s offset 25, which returned 0, is not required). If a page returns rows and none of the `Id`s are new, stop with `pager short` and do not request another offset. Keep the first page’s `TotalJobsCount`. If a later page’s `TotalJobsCount` is a positive integer and differs, stop incomplete with `pager short`. If item `Offset` does not equal the requested offset, stop `pager short`. Collection `offset` stays 0 and is not that check. The page cap is 8 requisition responses. The HTML GET and detail GETs do not count toward that cap.

For each listed job it GETs the detail resource, up to 80 details in one crawl. The apply URL is `https://{host}/hcmUI/CandidateExperience/{lang}/sites/{sitePath}/job/{Id}`, using the site path segment, not the site number.

A listing-page response with status 401, 403, or 429, a non-empty `stop`, a status other than 200, an empty body, or JSON that is not one wrapper item with a list `requisitionList`, stops the walk. Keep rows already read. The listing is incomplete. Use `answer.stop` when it is set; otherwise `pager short` or `unreadable JSON`. A detail failure keeps that listing row, sets stop `job detail unread`, and does not drop the row. Do not start another detail after a politeness stop. Missing `TotalJobsCount` after a readable page: keep that page’s rows, do not request another offset, stop `stated total unread`. Zero rows and `TotalJobsCount` 0: complete empty catalogue.

`read()` of a recognised shell must not return `None`, or `read_listing` falls through to the generic JSON reader. `fetch=None` keeps any rows already parsed and uses stop `job detail unread` when the unique count equals the total, or `stated total unread` when it does not.

P2 changes the probe for this reader only. `probe.py` may call `read()` with a fetch that allows one more GET: the offset-0 requisition URL on the listing host, `Accept: application/json`. Every other request, including offset 25 and every detail GET, returns stop `first page only`. Do not raise `PROBE_REQUESTS` (6) or `PROBE_SECONDS` (20). Other readers keep the probe’s current `fetch=None`. If that one page’s unique count equals `TotalJobsCount`, the probe listing is incomplete with stop `job detail unread` (AGRA still shows Finance Intern and `location_raw` Kenya). If the unique count is still below the total, stop `stated total unread` and keep the rows already read. Admin Simulate already passes the crawl’s reader fetch, so Simulate may page and read details.

Rejected: JavaScript or a browser crawl. Rejected: POST. Rejected: treating the listing HTML as the catalogue. Rejected: using the path segment as `siteNumber`. Rejected: following `data-apibaseurl` to the host root. Rejected: using an employer careers page as the stored listing URL. Rejected: trusting collection `hasMore`. Rejected: form-encoding the finder query.

### Repository pattern to mirror

| Piece | Pattern |
| --- | --- |
| Closest sibling | **Workday**: first response, then further requests through `fetch`, with a page cap. Oracle stays GET-only |
| Registration | New `OracleListingReader`, `name` `oracle-listing`, in `api_readers()` **after** `TaleoListingReader` and **before** `WorkdayReader`. `source_types = frozenset({"api", "json"})`. `record_class = "api"`. Each candidate sets `record_class` to `api`. Wave A `source_type` **`api`**. Update the exact `api_readers()` order assertions in `tests/test_feed_readers.py` and `tests/test_ats_feed_readers.py`, and the Taleo order assertion that sits between Breezy and Workday |
| Host budget | `budget_group = "oracle"`; `HOST_GROUP_LIMITS["oracle"] = (12, 60.0)` — Candidate Experience hosts share Oracle infrastructure |
| Admission | `record_class` `api`. An `api` row admits when `deadline` or `location_raw` is present. Supply `location_raw` from `PrimaryLocation` |
| Fixtures / tests | Redacted AGRA listing HTML and AGRA requisition JSON. Do not invent an AGRA detail body and do not copy the NRC detail onto Id `82`. Redacted NRC offset-0 and offset-25 requisition JSON, and the NRC detail JSON for Id `22044` only, with contact keys and `MediaThumbURL` removed. Abt listing HTML snippet so `JoinAbt` and `CX_3001` stay distinct. Tests with no network |

### Field mapping

| Candidate field | From the listing and the detail GET |
| --- | --- |
| `title` | Detail `Title` when present, otherwise listing `Title`. Keep a numeric prefix such as Qatar Foundation’s `100000003270.` |
| `apply_url` | Site job URL built from host, language segment, site path segment, and `Id` |
| `reference` | `Id` |
| `location_raw` | `PrimaryLocation`, then each `secondaryLocations[].Name` that is non-empty and not already included, joined with `; `. Do not read `categoriesFacet`, `organizationsFacet`, or `workplaceTypesFacet` `Name` values |
| `locations` | The same place names as a list when `location_raw` is set |
| `is_remote` | True only when `WorkplaceType` is `Remote`, ignoring case. Leave it unset otherwise |
| `posted_on` | Leading `YYYY-MM-DD` of detail `ExternalPostedStartDate`, otherwise listing `PostedDate`. Do not shift the calendar day by timezone |
| `deadline` | Leading `YYYY-MM-DD` of detail `ExternalPostedEndDate` when present. Do not shift the calendar day by timezone |
| `employment_type` | Detail `ContractType` when present, otherwise detail `JobSchedule` when present |
| `advert_language` | Detail `ContentLocale` when it is a language tag. Do not use listing `Language`, which was `US` |
| `description` | Detail `ExternalDescriptionStr`, then `ExternalResponsibilitiesStr`, then `ExternalQualificationsStr` only. Do not map `CorporateDescriptionStr`, `OrganizationDescriptionStr`, `InternalQualificationsStr`, or `InternalResponsibilitiesStr`. When stripping tags, turn block tags into whitespace and unescape HTML entities. Join non-empty parts with a blank line. If the detail is unread, listing `ShortDescriptionStr` when present |
| Completeness | Complete when every listing page needed for `TotalJobsCount` was read, the unique row count equals that total, and every listed job’s detail GET succeeded. A short last page is complete when the unique count equals the total. Otherwise incomplete, with stop `stated total unread`, `page cap`, `pager short`, `job detail unread`, `detail cap`, `unreadable listing`, or `unreadable JSON`. Zero rows and a stated total of 0: complete empty catalogue. Missing `data-sitenumber`, an API base on another host, or unreadable JSON: incomplete |

A failed detail GET keeps the listing row and marks the listing incomplete. Jobs past the detail cap keep listing fields and mark the listing incomplete.

### Board recognition

Lowercase the hostname and require a full match of one DNS label, `.fa.`, one DNS label, `.oraclecloud.com`. A label is `[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?`. This covers `ekjd.fa.em2`, `ekum.fa.em2`, `egpy.fa.us2`, and `fa-eolw-saasfaprod1.fa.ocs`. Reject any other host, including `static.oracle.com`, an employer careers host, and a host root.

The path must be `/hcmUI/CandidateExperience/{lang}/sites/{sitePath}` plus nothing, `/jobs`, or `/requisitions`. `{sitePath}` is the single segment after `/sites/` and matches `[A-Za-z0-9_]+`. `{lang}` is the segment immediately before `sites` when it matches `[A-Za-z]{2}`; otherwise use `en`. Ignore the query and the fragment. Rewrite the stored URL to `https://{host}/hcmUI/CandidateExperience/{lang}/sites/{sitePath}/jobs` with no query and no fragment. Reject `/job/{id}`, `/tc-join`, `/join-talent-community`, and any other extra segment. A later segment such as `job` or `22044` must not become the site path. No employer allowlist for recognition. Wave A onboard list is separate. `first_request` returning none for `www.nrc.no` and `www.abtglobal.com` keeps those careers pages off this reader.

Stored Wave A `careers_url`: `https://ekjd.fa.em2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX/jobs`.

### Rejected alternatives

| Alternative | Why rejected |
| --- | --- |
| NRC as Wave A | Strong humanitarian fit, and 36 jobs across two listing pages. AGRA has 1 job, so the first live crawl is the smallest complete proof |
| Listing fields only | The listing leaves the deadline and the long advert empty. The detail GET is a public read of the same host |
| Path segment as site number | Abt’s path is `JoinAbt` and its site number is `CX_3001` |
| Collection `hasMore` as the pager | It was false while NRC still had another page |
| Fetch the Candidate Experience script | The body exceeds the size limit, and the requisition GET already returns the jobs |
| Probe with no requisition GET | The listing HTML has no jobs, so Check address would report 0 |

---

## 1. Build sequence (after plan approve)

### P1 — Fixtures from this capture

This investigate already captured the listing pages, the requisition JSON, and one detail JSON. After the plan is merged, P1 writes redacted fixtures from those bodies. No fresh host GET is part of P1. A later W-40 still starts with its own cool-down re-check, under that onboard approval.

1. Save redacted AGRA listing HTML and AGRA requisition JSON under `apps/backend/tests/fixtures/oracle/`. Do not invent an AGRA detail body and do not copy the NRC detail onto Id `82`.
2. Save the NRC offset-0 requisition JSON, redacted, and the NRC offset-25 JSON, redacted.
3. Save the NRC detail JSON for Id `22044` only. Remove `ExternalContactEmail`, `ExternalContactName`, and `HiringManager`. Also remove `MediaThumbURL`. Use that detail only when the listing `Id` is `22044`.
4. Save an Abt HTML snippet that keeps `<base href="/hcmUI/CandidateExperience/en/sites/JoinAbt"` and `data-sitenumber="CX_3001"`.
5. Keep raw bodies gitignored. Records of the fixtures go with the reader PR.

### P2 — Reader code PR (new branch from `origin/main` after plan merge)

1. Recognise Candidate Experience URLs; `first_request` is the rewritten listing HTML GET.
2. Read `data-sitenumber`; GET requisition pages; GET details; map fields as above.
3. Register the reader; `HOST_GROUP_LIMITS["oracle"] = (12, 60.0)`.
4. Change the probe for this reader only, as described above.
5. Tests, **no network**: recognition of `/jobs`, `/requisitions`, and a site root; rewrite to `/jobs`; rejection of an employer careers page, `static.oracle.com`, a missing site segment, `/job/{id}`, and `/tc-join`; a hyphenated host such as `fa-eolw-saasfaprod1.fa.ocs.oraclecloud.com` is recognised; AGRA fixture calls `read(Response(200, agra_html), source, fetch=fake)`, where `fake` returns the AGRA requisition JSON for the offset-0 URL and fails the detail GET, and expects title Finance Intern, `location_raw` Kenya, and incomplete stop `job detail unread`; the same AGRA listing with a successful detail fixture is not required; NRC pages combine to 36 unique ids and do not trust `hasMore`; a short last page whose unique count equals the total is not incomplete for that reason; a second page that repeats an id does not double-count and stops `pager short`; secondary location names join `location_raw`; facet `Name` values are not locations; `Remote` sets `is_remote`; listing `Language` `US` is not an advert language; the NRC detail for Id `22044` maps `ExternalPostedEndDate`, `JobSchedule`, `ContentLocale`, and the three external HTML fields, and does not map the corporate or internal description fields; a missing detail marks the listing incomplete and keeps the row; a stated total above the rows read is incomplete; 8 listing pages is the cap; 80 details is the cap; an API base on another host is incomplete; the finder contains `siteNumber=CX_3001` for the Abt snippet and the apply URL contains `/sites/JoinAbt/job/` plus the digit `Id`; the finder keeps raw `;` and `,`; a probe fetch allows only the offset-0 requisition GET and refuses offset 25 and details; reader order after Taleo and before Workday; `HOST_GROUP_LIMITS["oracle"] == (12, 60.0)`.
6. Independent code review; review fixes; open the reader PR; merge only after approval naming the head; user confirms **Render Live**. **No W-40 in P2.**

### P3 — W-40 Wave A (AGRA only)

Separate onboard approve after Render Live; signed-in admin; cool-down re-check; Check address → pending → Activate and queue the first crawl → Package 4 `org_focus`. Recommended `org_type` **ingo** (survey: INGO member or funder by income). `source_type` **api**. `careers_url` = `https://ekjd.fa.em2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX/jobs`. Expect Check address to show Finance Intern with `location_raw` Kenya, and expect the probe listing to stay incomplete while details are unread. Expect the crawl to admit the one current job when it has a location or a deadline. No NRC / Abt / Qatar Foundation in this onboard. Sign out after. Records PR, then merge approval naming the head. After merge: fast-forward the main folder if incoming commits do not touch local changes; delete the merged branch and any temporary worktree; confirm the survey raw archive is intact.

### P4 — Wave B later

Norwegian Refugee Council, Abt Associates, and Qatar Foundation — each needs its own onboard approve after Live. Recommended `org_type`: NRC **ingo**, Abt **ingo**, Qatar Foundation **foundation**, each confirmed at that later onboard. NRC `careers_url` is `https://ekum.fa.em2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_2019/jobs`. Abt `careers_url` is `https://egpy.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/JoinAbt/jobs`. Qatar Foundation `careers_url` is the recorded listing. UNDP and DT Institute stay later, and only after a cool-down. Cedars-Sinai stays out while it is classified product_unfit. NRC USA stays the same board as NRC.

---

## 2. Out of scope

Cornerstone; Taleo Wave B; JazzHR Wave B; Breezy Wave B; CA discovery waves; DC Pack 2; frontend; production crawl without a named approval; Paycom / Recruitee / SmartRecruiters; any Oracle POST or other non-GET method; fetching the Candidate Experience script in the reader.

---

## 3. Approval paste (plan)

> Approve Oracle Recruiting Cloud reader plan `docs/architecture/oracle-reader-plan.md` (GET Candidate Experience listing reader for `*.fa.*.oraclecloud.com` and `*.fa.ocs.oraclecloud.com`; site number from `data-sitenumber`; requisition pages of 25; detail GET for the advert; Wave A = AGRA). Covers fixture prep from this capture + reader build + independent review + review fixes — not Render Live beyond naming it, not W-40, not production crawl.
