# Cornerstone listing reader plan (build-ahead)

**Status:** investigate **Done** 11 December 2026. Search POST and page-token decision **approved** 11 December 2026. Plan **approved** 11 December 2026 (career-site listing reader for `{tenant}.csod.com`; listing HTML GET; approved search POST to `rec-job-search/external/jobs` on the cloud host named by the listing, page size 25, with the anonymous listing token; detail GETs with the same token; Wave A = Project Hope). Independent plan review: Request changes; all must-fixes and should-fixes taken. Re-review: Approve with changes; both should-fixes taken. Fetch policy merged (PR #486, 11 December 2026) and reader merged (PR #487, 11 December 2026); Lightsail Live confirmed 12 December 2026. P3 W-40 Project Hope **Done** 12 December 2026 (source `a1fac576-ea65-4367-b239-912b8b684a7e`; 29 found / 29 inserted; listing complete). P3 Wave B **Done** 12 December 2026 for Première Urgence Internationale (`296528f3-197e-4f9a-b77b-22f957fc649f`; 19 found / 19 inserted; listing complete, counted) and **onboarded but incomplete** for World Bank Group (`21857921-0e93-40bf-a128-48c2371bb546`; 62 found / 62 inserted, no descriptions, stopped `job detail unread` after 15 s, not counted; the detail endpoint answers HTTP 401 with the listing token (read-only diagnostic 12 December 2026), so descriptions cannot be read; the job-ad endpoint also answers 401; source retired 12 December 2026 and its 62 jobs hidden). Packard was re-checked read-only (robots allowed; 6 jobs) and is not onboarded. IFC stays out.  
**Capture (investigate, Verified):** AidJobsBot via shared `fetch_url`. Raw bodies stay gitignored under `raw-html/cornerstone-investigate-2026-12-11/`. Artefact `docs/architecture/source-survey/cornerstone-investigate-2026-12-11.csv`. The approved search POST was not sent: the fetch policy still refuses any POST except Workday's job search.  
**Growth §7:** after Oracle Recruiting Cloud, **Cornerstone** (step F: 3 orgs, 75 UNjobs jobs). Paycom, Recruitee, Packard Cornerstone, EDF robots, and SmartRecruiters stay off the front of the queue.  
**Base tip when written:** `origin/main` = `12be37eb` (PR #482 Oracle AGRA records).  
**Hard rules:** honest crawler identity only (`AidJobsBot` + `care@aidjobs.co`); robots and refusals fail closed; no UA spoof, challenge solve, or IP rotate; no production probe / Activate / crawl / jobs DB write without a separate named approval. GET and HEAD stay the default. The only Cornerstone POST this plan may use is the search approved on 11 December 2026.

**User decisions this plan still needs (only these):**
1. **Plan approval** — given 11 December 2026. Covers the contract amendment record, the fetch-policy support as its own reviewed change, the cool-down capture of the approved search and one detail GET, fixture prep, the reader build, independent review, and review fixes. It does not cover Render Live beyond naming it, W-40, or a production crawl.
2. **Merge approval naming the head** of the plan PR, then of the policy PR, then of the reader code PR.
3. **Separate approvals later:** Render Live on the reader tip; W-40 Wave A onboard; any Wave B onboard.

---

## 0. Investigation notes (11 December 2026)

### Starting state (Verified)

| Claim | Evidence |
| --- | --- |
| `origin/main` tip `12be37eb` | git |
| No Cornerstone reader in `apps/backend` | repository grep |
| Step F: Cornerstone **3** orgs, UNjobs benchmark **75**; needs JavaScript **2**; plain page with job links **1** | `step-f-systems.csv` |
| Host pattern seen: `{tenant}.csod.com` | step F records and this capture |
| Listing HTML is a career-site shell with `cs-root` and no job paths | this capture |

### Recorded boards

| Organisation | Recorded address | Survey kind | This investigate |
| --- | --- | --- | --- |
| World Bank Group | `https://worldbankgroup.csod.com/ux/ats/careersite/1/home` | needs JavaScript | Fetched |
| Première Urgence Internationale | `https://www.premiere-urgence.org/rejoignez-nous/nos-offres-d-emploi/` | plain page with job links to `premiere-urgence.csod.com` | Fetched, including page 2 and the tenant shell |
| Project Hope - the People-To-People Health Foundation Inc | `https://projecthope.csod.com/ux/ats/careersite/2/home` | needs JavaScript | Fetched, including `?c=projecthope` |
| International Finance Corporation | same World Bank Group board | discover observation | Records only; not a separate tenant |
| David and Lucile Packard Foundation | `https://packard.csod.com/ux/ats/careersite/1/home` | held | Left out; not fetched |
| Public Health Institute | `https://www.publichealthcareers.org/jobs/us-ca/` | aggregator | Not fetched |

### Live boards (AidJobsBot, 11 December 2026)

| Organisation | Listing | Jobs a GET of the listing can read | Wave |
| --- | --- | --- | --- |
| World Bank Group | robots **200**, `Crawl-delay: 10`, path allowed. Listing **200**, shell, `cid` 1, `corp` `worldbankgroup`, cloud host `https://us.api.csod.com/`, no job paths | **0** | Wave B |
| Première Urgence Internationale | careers robots **200**, `Disallow: /cdn-cgi/`, path allowed. Page 1 **200**, **12** requisition links; page 2 **200**, **8** more requisition links and one consultancy link. Stated **21** offres. Tenant robots **200**, `Crawl-delay: 10`. Tenant listing is the same shell, `cid` 4, cloud host `https://eu-cdg.api.csod.com/` | **20** Cornerstone links on the own-site pages | Wave B. Own-site listing stays later |
| Project Hope | robots **200**, `Crawl-delay: 10`, path allowed. Listing **200**, shell, `cid` 2, `corp` `projecthope`, cloud host `https://us.api.csod.com/`, no job paths. `?c=projecthope` is the same shell | **0** | **Wave A canary (recommend)**, after the reader can see its jobs |

No challenge on any fetched page. World Bank and Project Hope listing pages carry `meta name="robots" content="noindex"`. That is a page instruction, not a `robots.txt` rule.

Recorded World Bank requisition `31528` returned **200**, the same shell, `reqid` `31528`, and no title. The older `https://worldbankgroup.csod.com/ATS/careersite/da.aspx` redirected to the applicant login page. One Première Urgence requisition GET returned **200**, shell, `reqid` `1881`, and `og:title` `Coordinateur·trice Logistique`. The job body is not in that HTML.

A service GET of `https://worldbankgroup.csod.com/services/x/career-site/v1/careersites/1?cultureId=1` without the page token returned **401** `CSOD Unauthorized Exception:Check your credentials.` Further service GETs stopped.

`https://us.api.csod.com/robots.txt` answered **404**, treated as allowed for `/rec-job-search/external/jobs`. `https://eu-cdg.api.csod.com/robots.txt` answered **200** with an HTML page titled Cornerstone. The robots parser found no rule, so the search path is allowed. Recheck both before the approved POST.

### Decision approved 11 December 2026

The user approved: allow the Cornerstone search POST only to `rec-job-search/external/jobs` on the cloud host named by the listing (`us.api.csod.com` or `eu-cdg.api.csod.com`), with the anonymous token from that listing, page size 25, and allow the detail GETs with the same token.

That decision is recorded here. It becomes the contract rule when the user approves merging the plan record that adds the §9 amendment below.

### Listing shell

The listing GET returns HTML with `div#cs-root`, `csodPlayerRouteInfo.cid`, and `csod.context` containing `corp`, `cultureID`, `cultureName`, `endpoints.cloud`, and `token`. The token is the anonymous token the page issues for its own requests. Fixtures replace it with `REDACTED_FIXTURE`. They also drop the maps key, the Facebook app id, and the tracker key.

The player script `home.controls.js` builds the search body and posts it to `endpoints.cloud + "rec-job-search/external/jobs"`. The player sets `Authorization: Bearer` plus the page token, and `CSOD-Accept-Language` to `cultureName`.

Search body keys, as the page builds them:

`careerSiteId`, `careerSitePageId`, `pageNumber`, `pageSize`, `cultureId`, `searchText`, `cultureName`, `states`, `countryCodes`, `cities`, `placeID`, `radius`, `postingsWithinDays`, `customFieldCheckboxKeys`, `customFieldDropdowns`, `customFieldRadios`.

On a first load with no query, `pageNumber` is 1, `pageSize` is 25, `searchText` is `""`, `states`, `countryCodes`, `cities`, `customFieldCheckboxKeys`, `customFieldDropdowns`, and `customFieldRadios` are empty arrays, `placeID` is `""`, and `radius` and `postingsWithinDays` are `null`. `careerSiteId` and `careerSitePageId` are the numeric `cid`. The player fills culture from career-site settings, which this reader does not fetch. Send the listing context instead: Project Hope and World Bank Group `cultureID` 1 and `cultureName` `en-US`; Première Urgence `cultureID` 13 and `cultureName` `fr-FR`. The cool-down confirms that pair.

The player reads `data.requisitions` and `data.totalCount`. Each row carries `requisitionId`, `displayJobTitle`, `locations`, `postingEffectiveDate`, and `postingExpirationDate`. Location display uses `city`, `state`, and `country`.

Detail GET named by the player: `/services/x/job-requisition/v2/requisitions/{id}/jobDetails?cultureId={cultureId}` on the listing host. The player reads `displayTitle`, `externalDescription`, `ref`, `jobAd`, `primaryLocation`, and `additionalLocations`. A second GET, `/Services/API/ATS/CareerSite/{cid}/JobRequisitions/{id}?useMobileAd=false&cultureId={cultureId}`, is used when the detail description is empty. The player reads the advert from `data[0].items[0].fields.ad`. The cool-down saves that response for one requisition. Do not invent the shape.

The live search JSON was not captured, because the POST was not allowed during the investigate. Field names above come from the saved player script. The cool-down after policy support confirms them before fixtures are written. If the live body uses a different total field or a different requisition list, the reader stops that source and the plan is amended before fixtures invent a shape.

### Robots posture

| URL | Result | Consequence |
| --- | --- | --- |
| `https://worldbankgroup.csod.com/robots.txt` | **200**; `User-agent: *`; `Crawl-delay: 10` | Listing, requisition, and detail paths **allowed** |
| `https://projecthope.csod.com/robots.txt` | **200**; `User-agent: *`; `Crawl-delay: 10` | Listing path **allowed** |
| `https://premiere-urgence.csod.com/robots.txt` | **200**; `User-agent: *`; `Crawl-delay: 10` | Listing and requisition paths **allowed** |
| `https://www.premiere-urgence.org/robots.txt` | **200**; `Disallow: /cdn-cgi/` | Careers path **allowed** |
| `https://us.api.csod.com/robots.txt` | **404** | Search path **allowed** |
| `https://eu-cdg.api.csod.com/robots.txt` | **200** HTML; no parsed rule | Search path **allowed** |

A later **401**, **403**, **429**, unreachable robots, or a challenge still fails closed. The service GET **401** without the token is a refusal of that unauthenticated request. It is not a reason to skip the approved token.

### Path choice (recommendation)

**Build a Cornerstone career-site reader** for `{tenant}.csod.com` listings under `/ux/ats/careersite/{cid}/home`.

`first_request` is the listing HTML GET. A recognised URL is rewritten to `https://{host}/ux/ats/careersite/{cid}/home`, keeping `?c={corp}` when the stored URL has that query. `read()` takes `cid`, `corp`, `cultureID`, `cultureName`, `endpoints.cloud`, and `token` from that HTML. Missing `corp`, missing culture, a `cultureName` that is not a language tag, or a URL `cid` that disagrees with the HTML `cid`, stops as `unreadable listing`.

Parse `endpoints.cloud` and POST the canonical URL. The captured values are `https://us.api.csod.com/` and `https://eu-cdg.api.csod.com/`. The cloud host must be exactly `us.api.csod.com` or `eu-cdg.api.csod.com`, with scheme `https`, no userinfo, and port absent or 443. Any other cloud host leaves the listing incomplete with stop `unreadable listing`.

Search POST: `https://{cloud-host}/rec-job-search/external/jobs`, no query, no fragment, page size 25, page number starting at 1 and bounded to 1..8. The body is exactly the keys above, with the empty first-load values, `pageSize` 25, and `pageNumber` advancing by 1. `careerSiteId` and `careerSitePageId` are the same positive integer. `cultureId` is a positive integer. Headers: `Authorization: Bearer` plus the listing token, `CSOD-Accept-Language` set to `cultureName`, and `Accept: application/json`. Header values are single-line. No cookies. The token is not logged, stored, written to a fixture, placed in an error, or copied into a candidate field.

Detail GET stays on the listing host: `https://{listing-host}/services/x/job-requisition/v2/requisitions/{id}/jobDetails?cultureId={cultureId}`, with the same two headers. `{id}` is the digit `requisitionId`. `{cultureId}` is the positive integer `cultureID` from the listing. If `externalDescription` is empty, one further GET of the job-ad path above may supply `data[0].items[0].fields.ad`. That GET uses the same token and stays on the listing host. Do not call `getSavedJob` or `getApplicantApplyStatus`.

Start at page 1. Advance the page number by 1. A page with fewer than 25 rows is the last page. If the unique `requisitionId` count then equals `totalCount`, that short page is complete. If the unique count is still below `totalCount`, stop, do not request the next page, and mark the listing incomplete with stop `pager short`. An empty page while the unique count is still below the total is the same stop. Once the unique count equals the total, do not request another page. If a page returns rows and none of the ids are new, stop with `pager short`. Keep the first page's `totalCount`. If a later page's `totalCount` is a positive integer and differs, stop incomplete with `pager short`. The page cap is 8 search responses. The listing HTML GET and detail GETs do not count toward that cap.

For each listed job, GET the detail resource. Detail GETs and job-ad GETs together stay within 40 requests on the listing host after the listing HTML, so the crawl stays inside the 10-second crawl delay, the 100-request budget, and the 600-second budget. The job-ad GET runs only when that detail has no `externalDescription`. The apply URL is `https://{host}/ux/ats/careersite/{cid}/home/requisition/{id}?c={corp}`.

A listing, search, or detail response with status 401, 403, or 429, a non-empty `stop`, a status other than 200, an empty body, or JSON that is not an object with a list `requisitions`, stops the walk. Keep rows already read. The listing is incomplete. Use `answer.stop` when it is set; otherwise `pager short` or `unreadable JSON`. A detail failure keeps that listing row, sets stop `job detail unread`, and does not drop the row. Do not start another detail after a politeness stop. Missing `totalCount` after a readable page: keep that page's rows, do not request another page, stop `stated total unread`. Zero rows and `totalCount` 0: complete empty catalogue.

`read()` of a recognised shell must not return `None`, or `read_listing` falls through. `fetch=None` keeps any rows already parsed and uses stop `job detail unread` when the unique count equals the total, or `stated total unread` when it does not.

The probe currently fetches `first_request` and, for Oracle only, one further GET. For this reader, `first_request` stays the listing HTML. The probe may then send the page-1 search POST only. Every later search page and every detail GET returns stop `first page only`. Do not raise `PROBE_REQUESTS` (6). Choose the timeout from the careers URL before the listing fetch. This reader's probe uses 45 seconds for the whole probe, including the wall clock and the crawl time budget, because the listing host asks for a 10-second crawl delay and the page-1 search waits on the API host. Other readers keep `PROBE_SECONDS` (20) and their current probe fetch. Both the crawl fetch and the probe's separate fetch forward `Authorization` and `CSOD-Accept-Language` only for the approved search POST and the two detail GET shapes. If that one page's unique count equals `totalCount`, the probe listing is incomplete with stop `job detail unread`. If the unique count is still below the total, stop `stated total unread` and keep the rows already read. Check address is incomplete on purpose. That is not a reason to skip Activate. Admin Simulate already passes the crawl's reader fetch, so Simulate may page and read details.

Rejected: JavaScript or a browser crawl. Rejected: a POST to any path other than `rec-job-search/external/jobs`. Rejected: a cloud host other than the two named above. Rejected: sending the token to any other host or path. Rejected: treating the listing HTML as the catalogue. Rejected: using Première Urgence's own-site careers page as this reader's stored URL. Rejected: fetching `home.js` or `home.controls.js` in the reader. Rejected: onboarding Packard Cornerstone in this plan. Rejected: fetching the older applicant-login address.

### Contract amendment to merge with this plan

**Amendment, decided by the user on 11 December 2026 (Cornerstone's job search; the agent's recommendation after the Cornerstone investigate), effective when the user explicitly approves merging this record.** This is a second fetch exception beside Workday. Workday's "except one" sentence is superseded only as to the count. Workday's limits stay as they are. A Cornerstone reader may send one POST, the search each employer's own career-site page sends, and may send the anonymous token from that listing on that POST and on the detail GETs. Its limits:

- **Destination:** `https://us.api.csod.com/rec-job-search/external/jobs` or `https://eu-cdg.api.csod.com/rec-job-search/external/jobs` only, with no query and no fragment, and only when the listing HTML names that same cloud host. Any other host or path stays out.
- **Body:** JSON with exactly these keys: `careerSiteId`, `careerSitePageId`, `pageNumber`, `pageSize` (25), `cultureId`, `searchText` (an empty string), `cultureName`, `states` (an empty array), `countryCodes` (an empty array), `cities` (an empty array), `placeID` (an empty string), `radius` (`null`), `postingsWithinDays` (`null`), `customFieldCheckboxKeys` (an empty array), `customFieldDropdowns` (an empty array), and `customFieldRadios` (an empty array). `careerSiteId` and `careerSitePageId` are the same positive integer. `pageNumber` is an integer from 1 to 8. `pageSize` is the integer 25. `cultureId` is a positive integer. `Content-Type: application/json`. The honest crawler identity.
- **Token:** the anonymous token from that listing HTML, sent only as `Authorization: Bearer` on this POST and on the detail GETs below, together with `CSOD-Accept-Language` set to the listing `cultureName`. Those two headers are allowed only on the two search POST URLs and the two detail GET shapes on a single-label `{tenant}.csod.com` host. Every other request refuses those headers. Header values are single-line. The identity is the crawler identity. No cookies. The token is not logged or stored. Any 3xx on a request that carries the token fails closed.
- **Details:** GET `https://{listing-host}/services/x/job-requisition/v2/requisitions/{id}/jobDetails?cultureId={cultureId}` on the source's own `{tenant}.csod.com` host, and, only when that answer has no `externalDescription`, GET `https://{listing-host}/Services/API/ATS/CareerSite/{cid}/JobRequisitions/{id}?useMobileAd=false&cultureId={cultureId}` on the same host.
- **Enforced by the fetch policy itself:** it refuses any method other than GET or HEAD, and any request body, except Workday's approved search and this Cornerstone search. For this POST it follows no redirect: any 3xx answer fails closed. Any 3xx on a detail GET that carries the token also fails closed. `Set-Cookie` stays ignored.
- **`robots.txt`:** checked by the crawler's RFC 9309 check inside this policy, with the crawler's own identity, for the search and detail paths. A `robots.txt` that cannot be reached forbids the POST.
- **Politeness:** a 403, 429 or challenge stops the source; a request budget per source and one shared by Cornerstone hosts (`budget_group` `cornerstone`, 12 requests per 60 seconds); one request at a time a few seconds apart; page cap and detail cap set in this plan.
- **If Cornerstone changes:** if the search answers only after a cookie or a further handshake, or its address or response shape changes, the reader stops that source and its canary warns; it does not adapt. A new endpoint needs a new decision.
- **Order and approvals:** the fetch policy's support for this request is its own pull request, a security-boundary change with an independent review; the Cornerstone reader follows in its own pull request. Any other method or request body to such a site needs its own decision.

### Repository pattern to mirror

| Piece | Pattern |
| --- | --- |
| Closest sibling | **Workday**: listing or search through `fetch`, with a page cap, plus the approved POST. **Oracle**: listing HTML first, then further requests, probe limited to the first listing page |
| Registration | New `CornerstoneListingReader`, `name` `cornerstone-listing`, in `api_readers()` **after** `OracleListingReader` and **before** `WorkdayReader`. `source_types = frozenset({"api", "json"})`. `record_class = "api"`. Each candidate sets `record_class` to `api`. Wave A `source_type` **`api`**. `marks()` is true when the page has `cs-root` and `csodPlayerRouteInfo`. Update the exact `api_readers()` order assertions in `tests/test_feed_readers.py`, both order assertions in `tests/test_ats_feed_readers.py`, `tests/test_oracle.py`, and `tests/test_taleo.py` |
| Host budget | `budget_group = "cornerstone"`; `HOST_GROUP_LIMITS["cornerstone"] = (12, 60.0)` |
| Admission | `record_class` `api`. An `api` row admits when `deadline` or `location_raw` is present. Supply `location_raw` from the listing locations, or from the detail locations when the listing has none |
| Request headers | `Request` may carry the two approved headers for this reader only. The crawl fetch and the probe fetch forward them only for the approved Cornerstone POST and the two detail GET shapes. Any other request that carries those headers is refused. A 3xx on a request that carries the token fails closed |
| Fixtures / tests | Redacted Project Hope listing HTML, with the token replaced. Search and detail fixtures come from the post-policy capture, redacted. World Bank and Première Urgence snippets keep `cid`, `corp`, and cloud host distinct. Tests with no network |

### Field mapping

| Candidate field | From the search row and the detail GET |
| --- | --- |
| `title` | Detail `displayTitle` when present, otherwise listing `displayJobTitle` |
| `apply_url` | `https://{host}/ux/ats/careersite/{cid}/home/requisition/{id}?c={corp}` |
| `reference` | `requisitionId` |
| `location_raw` | Each listing location's `city`, `state`, and `country`, empty parts dropped, joined with `, `; locations joined with `; `. If the listing has none, the same from detail `primaryLocation` and `additionalLocations` |
| `locations` | The same place names as a list when `location_raw` is set |
| `posted_on` | Leading `YYYY-MM-DD` of `postingEffectiveDate`. Do not shift the calendar day by timezone |
| `deadline` | Leading `YYYY-MM-DD` of `postingExpirationDate` when present. Do not shift the calendar day by timezone |
| `description` | Detail `externalDescription`, otherwise `data[0].items[0].fields.ad` from the job-ad GET. When stripping tags, turn block tags into whitespace and unescape HTML entities |
| `advert_language` | Listing `cultureName` when it is a language tag |
| Completeness | Complete when every search page needed for `totalCount` was read, the unique row count equals that total, and every listed job's detail GET succeeded. A short last page is complete when the unique count equals the total. Otherwise incomplete, with stop `stated total unread`, `page cap`, `pager short`, `job detail unread`, `detail cap`, `unreadable listing`, or `unreadable JSON`. Zero rows and `totalCount` 0: complete empty catalogue. Missing token, missing `cid`, missing `corp`, missing culture, a culture name that is not a language tag, a URL `cid` that disagrees with the HTML, a cloud host outside the two allowed names, or unreadable JSON: incomplete |

A failed detail GET keeps the listing row and marks the listing incomplete. Jobs past the detail cap keep listing fields and mark the listing incomplete.

### Board recognition

Lowercase the hostname and require a full match of one DNS label and `.csod.com`. A label is `[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?`. Reject any other host, including `us.api.csod.com`, `eu-cdg.api.csod.com`, and an employer careers host.

The path must be `/ux/ats/careersite/{cid}/home`, optionally followed by `/requisition/{digits}`, with an optional trailing slash. `{cid}` is digits. Ignore other query keys. Keep `c` only when it matches `[A-Za-z0-9-]+`. Rewrite to `https://{host}/ux/ats/careersite/{cid}/home`, adding `?c={value}` when that query was present. Reject `/ATS/careersite/`, login paths, and any other extra segment. No employer allowlist for recognition. Wave A onboard list is separate. `first_request` returning none for `www.premiere-urgence.org` keeps that own-site page off this reader.

Stored Wave A `careers_url`: `https://projecthope.csod.com/ux/ats/careersite/2/home`.

### Rejected alternatives

| Alternative | Why rejected |
| --- | --- |
| World Bank Group as Wave A | 58 UNjobs jobs, and the recorded requisition `31528` had no title. Project Hope is the smaller first live proof once jobs are visible |
| Première Urgence own-site listing as this reader | That page is readable by GET and is a later own-site listing, not the Cornerstone search |
| Listing HTML as the catalogue | The shell has no jobs |
| Unauthenticated service GET | It returned 401 |
| Search without the page token | The approved decision sends the anonymous token from that listing |
| Fetch the player scripts in the reader | The listing HTML already names the cloud host and the token |

---

## 1. Build sequence (after plan approve)

### P0 — Contract record and policy support

1. Merge this plan, including the §9 amendment, only after plan approval and a merge approval naming the head.
2. Open the fetch-policy change on its own branch from `origin/main`. Allow only the approved Cornerstone POST and the two detail GET shapes, with the token headers limited to those requests. Refuse any other Cornerstone POST, any other cloud host, a body that differs from the approved keys, and a redirect on the POST.
3. Tests with no network: the approved POST is accepted; a different path, host, page size, page number outside 1..8, mismatched site ids, or extra key is refused; the two token headers are refused on any other URL; a header value with a line break is refused; Workday's POST stays accepted; any other POST stays refused; a 3xx on a request that carries the token fails closed; detail GET headers are not forwarded to another host.
4. Independent review of that security-boundary change; review fixes; open the policy PR; merge only after approval naming the head.

### P1 — Cool-down capture and fixtures

After the policy change is on the branch used for the capture, and before fixtures are written:

1. AidJobsBot cool-down: recheck robots for `projecthope.csod.com`, `us.api.csod.com`, and the Project Hope listing. Then the page-1 search POST for Project Hope, and one detail GET for the first requisition id if the search returns a job. Also send one job-ad GET for that same first requisition, even when `externalDescription` is present, so the nested advert path is confirmed. Do not invent the shape. Confirm the listing culture pair. Stop on challenge, refusal, or robots failure.
2. If World Bank or Première Urgence shapes are needed for fixtures, one page-1 search POST each, after their robots recheck. No Packard request.
3. Save redacted Project Hope listing HTML under `apps/backend/tests/fixtures/cornerstone/`, with the token replaced by `REDACTED_FIXTURE`. Commit those fixtures on the reader branch only, after the policy merge.
4. Save the redacted page-1 search JSON, the detail JSON if one was returned, and the job-ad JSON if that GET ran. Drop tracker keys and any token.
5. Keep raw bodies gitignored. If the live JSON does not match the script field names, stop and amend the plan before writing fixtures. If the Project Hope search returns no jobs, do not proceed to Wave A; change the canary first.

### P2 — Reader code PR (new branch from `origin/main` after the policy merge)

1. Recognise Cornerstone career-site URLs; `first_request` is the rewritten listing HTML GET.
2. Read the listing context; POST search pages of 25; GET details; map fields as above.
3. Register the reader; `HOST_GROUP_LIMITS["cornerstone"] = (12, 60.0)`.
4. Change the probe for this reader only, as described above.
5. Tests, **no network**: recognition of the home path and a requisition path rewritten to home; rejection of an employer careers page, a cloud host, the applicant-login path, and `www.premiere-urgence.org`; `marks()` is true for the captured shell; Project Hope fixture calls `read()` with a fake fetch that returns the page-1 search JSON and fails the detail GET, and expects the first title, `reference` equal to `requisitionId`, `location_raw` when present, and incomplete stop `job detail unread` when the unique count equals the total; a short last page whose unique count equals the total is not incomplete for that reason; a second page that repeats an id stops `pager short`; a stated total above the rows read is incomplete; 8 search pages is the cap; 40 listing-host detail and job-ad GETs together is the cap; a cloud host other than the two allowed names is incomplete; a URL `cid` that disagrees with the HTML is incomplete; the token is absent from fixtures, logs, and candidate fields; a probe fetch allows only the page-1 search POST and refuses later pages and details; reader order after Oracle and before Workday; `HOST_GROUP_LIMITS["cornerstone"] == (12, 60.0)`.
6. Independent code review; review fixes; open the reader PR; merge only after approval naming the head; user confirms **Render Live**. **No W-40 in P2.**

### P3 — W-40 Wave A (Project Hope only)

Separate onboard approve after Render Live; signed-in admin; cool-down re-check; Check address → pending → Activate and queue the first crawl → Package 4 `org_focus`. Recommended `org_type` **ingo** (survey: INGO member or funder by income). `source_type` **api**. `careers_url` = `https://projecthope.csod.com/ux/ats/careersite/2/home`. Expect Check address to show the current Project Hope jobs the page-1 search returns, and to stay incomplete with `job detail unread` when page 1 covers `totalCount`, or `stated total unread` otherwise. That incomplete probe is not a reason to skip Activate. If the cool-down search returns no jobs, do not onboard. Expect the crawl to admit jobs that have a location or a deadline. No World Bank Group, Première Urgence, IFC, or Packard in this onboard. Sign out after. Records PR, then merge approval naming the head. After merge: fast-forward the main folder if incoming commits do not touch local changes; delete the merged branch and any temporary worktree; confirm the survey raw archive is intact.

### P4 — Wave B later

World Bank Group and Première Urgence Internationale — each needs its own onboard approve after Live. Recommended `org_type`: World Bank Group **other**, confirmed at that later onboard; Première Urgence **ingo**. Première Urgence's Cornerstone `careers_url` is `https://premiere-urgence.csod.com/ux/ats/careersite/4/home?c=premiere-urgence`. The own-site listing `https://www.premiere-urgence.org/rejoignez-nous/nos-offres-d-emploi/` stays a later own-site step if that GET catalogue is wanted without the Cornerstone search. International Finance Corporation stays the World Bank Group board, not a separate source. Packard Cornerstone stays off the front of the queue. Public Health Institute stays out as an aggregator.

---

## 2. Out of scope

Oracle Wave B; Taleo Wave B; JazzHR Wave B; Breezy Wave B; CA discovery waves; DC Pack 2; frontend; production crawl without a named approval; Paycom / Recruitee / SmartRecruiters; Packard Cornerstone; any Cornerstone POST other than the approved search; sending the page token to any other path; fetching the player scripts in the reader; Première Urgence own-site onboarding.

---

## 3. Approval paste (plan)

> Approve Cornerstone reader plan `docs/architecture/cornerstone-reader-plan.md` (career-site listing reader for `{tenant}.csod.com`; listing HTML GET; approved search POST to `rec-job-search/external/jobs` on the cloud host named by the listing, page size 25, with the anonymous listing token; detail GETs with the same token; Wave A = Project Hope). Covers the contract amendment record, the fetch-policy support and its independent review, the cool-down capture of the approved search, fixture prep, reader build, independent review, and review fixes — not Render Live beyond naming it, not W-40, not production crawl.
