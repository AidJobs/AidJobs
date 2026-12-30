# AidJobs — Crawler completion plan

**Status:** Recorded execution plan. B5 recorded on 8 November 2026; one completion line stays open, the geocoder (B5 record). B1, C1, C3, and the C4 reader are on `main` and deployed to Render. PR #7 (`0475b28`) carried B1, C1, C3, and the unwired reader. PR #8 (`818e569`) replaced the generic detail regex with the reader. PR #9 (`6c453c8`) reads a reader deadline day-first. PR #11 (`4947d44`) reads UNICEF job cards when AI extraction produces nothing; it was verified live on 18 October 2026. Progress and open work are tracked in `docs/architecture/progress-ledger.md`. C2 labels are recorded. The B3 identity preflight is recorded as a repository reading, and the keys stored on production rows are not verified. ICRC passed a live check on 17 October 2026; see C4 status. The C4 confirmation fetch is re-scoped below and is not implemented. Coverage beyond ICRC is not established. This record is not permission to implement the confirmation fetch, change UNICEF handling, or write to the jobs database.
**Contract:** `docs/architecture/aidjobs-migration-contract.md`
**Recorded:** 10 October 2026, after Gate 11 (`9d5666b`) and the reliability fix (`28b9efc` on Render). B1 verification recorded the same day. B1 commit status updated the same day. B2 contract audit recorded 11 October 2026. Offline coverage map recorded 12 October 2026. Coverage evaluation plan and labelling rules recorded the same day. Coverage evaluation results recorded 12 October 2026. C1–C5 coverage implementation contract recorded 12 October 2026. C1 decoding committed locally the same day as `cd6d63c`. C2 labels recorded the same day, and the blanket structured-field rule was withdrawn. The B3 repository identity preflight and the narrowed C3 contract were recorded the same day. C3 admission was committed locally on 12 October 2026 as `99f4d2a`. The C4 reader contract was recorded 13 October 2026. Its JSON-LD shape, empty-value, and label-pairing rules were recorded 14 October 2026. PR #7 merged 14 October 2026 as `0475b28`. PR #8 merged 17 October 2026 as `818e569`, and PR #9 the same day as `6c453c8`. Each deployed to Render. The ICRC live check, the confirmation-fetch re-scope, and the open findings after C4 integration were recorded 18 October 2026. PR #11 merged the same day as `4947d44` and deployed to Render.

This is the crawler-specific hardening roadmap. It is not the entire architecture reset. Follow it until the completion criteria are marked. Do not start a gate until its preflight is approved. Do not start the next crawler gate until the current gate’s verification is recorded.

The Meilisearch investigation is Track A. It is independent of every crawler gate in Track B. It does not gate, block, or replace the next crawler implementation gate.

## How to use this plan

Track B runs in order, one gate at a time:

1. Read-only preflight.
2. Approval.
3. Implementation plan.
4. Approval.
5. Code, tests, and a verification record.

Track A may run at the same time. A Track A finding is not permission to change crawler code. A Track B gate is not permission to reindex or repair Meilisearch.

If the repository contradicts this plan, stop and propose the smallest amendment. Do not improvise architecture.

## Principles

1. One production crawler path and one writer. HTML, RSS, and API use the same admission and persistence contract.
2. PostgreSQL is authoritative. Meilisearch is derived.
3. Preserve existing extraction order, identity rules, and the UNICEF reader. Amended on 27 October 2026 by the user's decision (contract §10, ledger W-11 and W-14): the crawler calls no AI service, and the old plugin registry with its UNDP, UNESCO, Amnesty, Save the Children, and generic plugins is removed. None of them ever ran in the current crawler (`SimpleCrawler`, since 4 December 2025). Bringing back AI or another site-specific reader is its own decision, with offline proof first. Amended on 8 November 2026 (contract §10, ledger W-04; effective when the user explicitly approves merging that record): the UNICEF reader is now the PageUp career-site reader, chosen by page structure rather than address, with the same card reading.
4. An incomplete or untrusted crawl must not expire or delete jobs.
5. Reject junk before persistence. A job-like URL is not enough.
6. Every server-side fetch follows one outbound-request policy, or it does not run.
7. Characterise current behaviour with tests before moving or replacing a stage.
8. If an audit finds the current code already meets the rule, record that and stop. Do not rebuild a finished gate.

## Closed crawler work

These stay closed.

- Gate 11, commit `9d5666b`: one `admit_batch`, called by HTML, RSS, and API before `save_jobs`. `persist_candidate` remains the only writer and rejects a dict without `admitted=True`. The authoritative Gate 11 record is `docs/architecture/gate-11-unified-admission.md`.
- Reliability fix, commit `28b9efc`, confirmed on Render: `finish_run` counts both `fail` and `failed`. RSS and API `save_jobs` roll back and re-raise. `ok` and `warn` still clear the failure counter. `crawl_logs.found` on the success path remains the pre-admission extraction count. A healthy crawl that writes nothing stays successful.
- Gate 7 already shows that a projection failure does not undo a PostgreSQL commit (`test_projection_failure_does_not_raise_or_write_jobs`). That test was not new work in `28b9efc`.
- Gate 5 record, amended by PR B ([PR #60](https://github.com/AidJobs/AidJobs/pull/60), security plan, stage 2; both changes decided by the user on 27 October 2026). Kept: the admin crawl returns the run's id, a duplicate request returns the open run, and the scheduler uses the same execution path. Changed:
  - A held lock with no running run starts again once it is older than the lock lifetime (25 minutes by default). Before, such a source never started again.
  - When finishing fails, only the owner releases the lock. There is no separate release in `finally`: the finish deletes the lock in the same transaction that closes the run, and only while the run is still `running`. If the finish fails twice, the lock stays until the lifetime passes and recovery counts the run once.
  - `tests/test_gate5_crawl_run.py` encodes both changes; `tests/test_crawl_ownership.py` checks them against PostgreSQL.
Parked decision, not an open implementation: HTML can still return `ok` when every per-row save failed, because `finish_run` does not read `counts.failed`. Issue #5 stays open for that case only. Do not reopen it inside the next gate. Reopened by the user's decision of 27 October 2026, inside PR B (security plan, stage 2, specification C6): each job's save gets its own savepoint, and a crawl whose every job failed to save is recorded `fail`. Built in [PR #60](https://github.com/AidJobs/AidJobs/pull/60) as its own commit, `31d1b7a`; merged as `f4059f0` and live on 28 October 2026. On `main`'s code, one failing job among three left no row stored while `save_jobs` reported one inserted (security plan, PR B implementation record). Issue #5 was closed as completed on 29 October 2026, with the user's approval.

## Track A — Meilisearch investigation

Independent of every crawler gate below.

Purpose: explain why `add_documents` returned an empty body after the UNICEF crawl, so the ten committed jobs were not projected.

Allowed: read code, read existing logs, and read-only checks of whether those documents are absent.

Forbidden until a separate repair is approved: production crawl, reindex, projection code change, and any change to admission, persistence, or fetch.

Exit: a written boundary. Either the request never reached Meilisearch, Meilisearch rejected it, or the client failed while parsing an empty success body. Name the smallest repair and stop. Do not implement it in this track.

This track does not have to finish before Track B1 starts.

## Track B — crawler gates

### B1. Outbound fetch policy

Committed locally on 10 October 2026 as `faf00d1` and verified against the approved plan. The verification record below is part of this plan. Unverified items stay unverified until a later check records them. They do not by themselves expand B1. The B2 contract audit is recorded below and does not approve an admission change.

One change, not two. Wire the existing `contracts/fetch.py` policy into the HTML, RSS, and API fetchers, and include all of the following in that same gate:

- Block loopback, private, reserved, and link-local addresses, cloud metadata endpoints, and prohibited internal hostnames.
- Check the address that is actually connected, including DNS resolution.
- Revalidate every redirect destination.
- Fail closed when an address was not evaluated.
- Enforce connection and read timeouts.
- Enforce a response-size limit before an unbounded body is loaded.
- Keep permitted protocols explicit.
- Bound retries and concurrency so a failure cannot multiply load.

The browser path fails closed when it cannot enforce this policy. Do not install or expand Playwright in this gate. Render already crawls without it.

Confirm the public Find & Earn arbitrary-URL fetch is still gone. That is a check, not a new feature.

Preflight before any edit. Do not change admission, persistence, extraction, identity, lifecycle, or Meilisearch in this gate.

Exit: the three live fetchers call the policy, a blocked address never connects, a redirect to a blocked address fails, oversized and timed-out responses fail closed, and tests cover those cases.

Tightened on 2 November 2026, with the user's approval, in the security plan's "Shared fetch policy gaps" pull request: the refused ranges are listed in `contracts/fetch.py` rather than taken from Python's own lists, which differ between patch releases; only ports 80 and 443; DNS lookups limited to 10 seconds on their own threads; a total time limit per fetch; and only known request headers kept after a redirect to another origin. Its record is in `security-hardening-plan.md`.

Extended on 7 November 2026 (ledger W-34; growth plan, section 4.2 and step 4.2), with the user's approval: the policy sets the one crawler identity and refuses a caller's own; only GET and HEAD leave it; `robots.txt` (RFC 9309) is checked before every hop, redirects included, with no switch to skip it; one request at a time per host, a few seconds apart; each crawl spends a request and time budget; and after a refusal or a challenge the crawl's later requests fail without being sent. The time limit per fetch now counts the request's own hops, not the wait for its host or its `robots.txt`.

#### B1 verification record

Recorded 10 October 2026 from a read-only review, then updated the same day after the local commit. No production crawl, reindex, or data change was run. The implementation is local commit `faf00d1`, message `fix: enforce outbound fetch security policy`. It is not pushed or deployed. The verification documentation commit `9ba9eee` remains unchanged.

Changed files, and only these, belong to B1:

- `.github/workflows/ci.yml`
- `apps/backend/app/sources.py`
- `apps/backend/contracts/fetch.py`
- `apps/backend/contracts/outbound.py` (new)
- `apps/backend/crawler_v2/api_crawler.py`
- `apps/backend/crawler_v2/rss_crawler.py`
- `apps/backend/crawler_v2/simple_crawler.py`
- `apps/backend/tests/test_outbound_fetch.py` (new)

Verified from the implementation and from `apps/backend` test output `41 passed, 7 warnings in 66.07s` for `tests/test_outbound_fetch.py`, `tests/test_gate3_contracts.py`, and `tests/test_gate1_safety.py`:

- The TCP connection target and the TLS hostname are demonstrated separately. The test records a connect to the pinned address `8.8.8.8` and `start_tls` `server_hostname` `jobs.example`.
- A prohibited DNS answer, an empty answer list, a resolver error, and a blocked hostname do not connect.
- Each hop uses its own pool. Success, a two-hop redirect, the redirect limit, a private redirect, a chunked size failure, a connect timeout, and an unexpected exception close the pool. Redirect-limit and chunked size-failure cases also record stream close.
- The initial request is not a redirect. Exactly 20 redirects are followed. A further redirect is not connected.
- A HEAD redirect stays HEAD.
- `Authorization` is sent on the first host and omitted after a cross-host redirect. The same cross-host test also omits `Cookie` and `Proxy-Authorization`. The initial request still carries all three caller-supplied headers.
- The body is counted from streamed chunks. A declared `Content-Length` does not replace that count. Tests use small `max_bytes` overrides. The implementation cap is `MAX_RESPONSE_BYTES` = 5 MiB.
- A connect timeout becomes a fetch failure and closes the pool.
- A read timeout while consuming the response body becomes a fetch failure, closes the response and the per-hop pool, and does not pass a document to parsing. RSS does not call its feed parser, the API does not call `json.loads`, and HTML returns `0, ""`.
- `fetch_html` does not call `BrowserCrawler`. The browser argument is ignored.
- RSS, API, and admin HEAD go through the shared fetch. Find & Earn public arbitrary-URL fetch remains absent.
- CI ruff and pytest lists include `tests/test_outbound_fetch.py`. `contracts/` was already in the ruff list, so `fetch.py` and `outbound.py` are linted with it.
- `POST /api/admin/sources/{source_id}/test` is registered to `test_source` in the FastAPI route table. `test_source` retains `Depends(admin_required)`. Both HEAD branches call `_policy_head`. `_policy_head` is not itself a route.

The corrected targeted run, from `apps/backend`, was `43 passed, 7 warnings in 68.25s` for `tests/test_outbound_fetch.py`, `tests/test_gate3_contracts.py`, and `tests/test_gate1_safety.py`. Ruff passed on `tests/test_outbound_fetch.py` and `contracts`.

Explicitly unverified. Do not treat these as demonstrated:

- The GitHub Actions job was not executed. Only the local pytest command above was run.
- No live TLS handshake was performed. The test records the hostname passed to `start_tls`. It does not show a certificate check against a real server.
- The streaming cap is tested with small limits. A 5 MiB body was not sent.
- The first size-limit case does not itself assert that the response and pool were closed. Cleanup for a size failure is asserted on the separate chunked case.

Deployed behaviour remains unchecked until B5, or until a separate deploy check is recorded. Checked in B5 on 8 November 2026 (B5 record). A live TLS handshake through the policy is now shown by every production crawl since 14 October 2026, all over `https` with certificate checks; a 5 MiB body is still not sent anywhere.

#### Files that must stay outside B1

These two working-tree files were already modified before B1. After `faf00d1` they remain modified and unstaged. Their remaining diff is only Pyright ignore comments. Do not stage, commit, revert, or fold them into a B1 change.

- `apps/backend/scripts/diagnose_enrichment_bias.py`: `# pyright: ignore[reportMissingModuleSource]` on the `psycopg2` and `RealDictCursor` imports.
- `tests/test_link_heuristics.py`: `# pyright: ignore[reportMissingImports]` on `pytest` and `core.extraction_heuristics`; `# pyright: ignore[reportMissingModuleSource]` on `bs4`; `# pyright: ignore[reportUndefinedVariable]` on `extract_contact_info`.

### B2. Extraction and admission audit

Read-only unless a preflight proves a specific defect.

Confirm JSON-LD, metadata, DOM heuristics, regex fallback, RSS, API, and the existing source plugins still run in their current order. Do not reorder AI extraction. Keep the current UNDP, UNESCO, and UNICEF rules. (Amended 27 October 2026, principle 3: the old plugins and AI extraction are removed; the UNICEF reader and the UNDP detail-page rules stay.)

Check representative sources with fixtures. Separate genuine vacancies from landing pages, search pages, pagination, and unrelated content. Do not raise a rejection threshold unless a fixture shows junk passing and a genuine vacancy of the same shape still passes.

Do not run production crawls in this audit.

Exit: a record of what was checked, what passed, and any defect. A defect gets its own approved fix. The audit itself does not retune admission.

#### B2 verification record

Recorded 11 October 2026 from a read-only preflight of the local tree through `e383627`, including unpushed `faf00d1`. No production crawl, live source request, reindex, or data change was run. The deployed backend was not checked.

The local extraction and admission implementation follows the current contract. From `apps/backend`, `tests/test_link_admission.py` passed: `17 passed in 0.14s`. HTML, RSS, and API each call `admit_batch` once, before `save_jobs`. No new B2 code defect was found. The pipeline extractor import failure is the parked Issue #4 circular import. RSS and API catch it and use their simple fallbacks. It does not open an admission or extraction-order change.

This audit does not show that the generic crawler supports most independent organisation career pages. An ordinary HTML link is admitted only when its URL family repeats: two or more numeric IDs under a vacancy-like path, or two or more UUID paths. A title, employer, location, or deadline does not admit that link. JSON-LD candidates marked `job_posting` can qualify on one structured field. RSS needs a deadline. An API candidate needs a deadline or a location. Existing fixtures do not cover a representative range of independent listing pages.

Admission thresholds stay as they are. Do not retune admission from this record.

B3, identity and upsert, remains the next contract gate. B3 does not answer coverage.

#### Generic coverage map

Recorded 12 October 2026 from the local code and offline tests. No live career site was fetched. Detail-page enrichment was not run, because it fetches a URL. Source-specific plugins are not generic coverage. The pipeline fixture tests were not collected because of the parked Issue #4 circular import.

The generic HTML path accepts three shapes through `admit_batch`:

- A repeated numeric URL family: at least two IDs under one path that contains `job`, `jobs`, `vacancy`, `vacancies`, `position`, `positions`, `requisition`, `requisitions`, `opening`, or `openings`. One matching URL is rejected.
- A repeated hyphenated UUID family. No vacancy word is required. A 32-character hex string is not a UUID.
- A JSON-LD candidate marked `job_posting` with a title, an apply URL, and one of `location_raw`, `deadline`, or `employment_type`. `employer` is not an admission field.

RSS is separate: a deadline is required. An API candidate is separate: a deadline or `location_raw` is required. Identifiers alone do not qualify.

An ordinary HTML link with a title, employer, location, or deadline is rejected with `no_qualifying_family` when its numeric or UUID family does not repeat. That is the current rule. The tests demonstrate plausible URL shapes, not saved pages from independent organisations. Existing fixtures do not show whether those sites repeat a qualifying family or publish JSON-LD.

From `apps/backend`, `tests/test_link_admission.py` and `test_validate_rejections_are_recorded_on_the_crawl` passed: `18 passed in 0.36s`.

Admission thresholds stay as they are. Do not retune admission from this map. The coverage evaluation plan is recorded below. It does not authorise a fetch.

#### Career-site coverage evaluation

Approved 12 October 2026 as a plan. No site has been fetched for this evaluation. Admission thresholds, extraction order, and admission predicates stay as they are. B3 remains the next contract gate and is not part of this evaluation.

The measurement is the current generic HTML path only: `extract_jobs_from_html` on one saved listing response, then one `admit_batch` call with class `html`. Do not call `crawl_source`, a source plugin, detail-page enrichment, the AI extractor, or `save_jobs`. UNICEF, UNDP, UNESCO, Amnesty, and Save the Children stay out. ReliefWeb’s API preset is not this sample. RSS and API admission stay out.

Two counts stay separate, each with its denominator. Unknown items stay out of both.

- Genuine vacancies missed / confirmed genuine vacancies assessed. A confirmed vacancy needs visible evidence of one open role. A miss is a confirmed role that the listing batch does not admit. Split the numerator into roles with no candidate and roles rejected by admission.
- Irrelevant pages admitted / irrelevant pages assessed. Irrelevant means a landing page, search page, pagination page, news or profile page, tender, membership page, or application instructions. It counts as admitted only when that same listing batch admits it.

One saved listing is one admission batch. Do not merge pages to create a repeated family. A vacancy page can confirm one role and is not a second admission batch. A JavaScript shell with no vacancy links is an extraction miss. The current extractor returns JSON-LD postings before link extraction; roles hidden by that return are extraction misses. An ordinary HTML link with a title, employer, location, or deadline remains a miss when its numeric or UUID family does not repeat.

Labelling rules, recorded 12 October 2026. These rules govern the counts. They do not change admission.

- `family_key` collapses numeric segments and hyphenated UUIDs in the path only. A query parameter such as `job_id=` does not create `{id}`. Repeating `jobdescription.aspx?job_id=` in one batch cannot satisfy the numeric-family rule. That parameter is also outside the search-or-pagination pattern (`q=`, `page=`, `search=`, `filter=`).
- Ground truth follows the link destination. A visible role whose href is a membership, profile, tender, or event page is that kind of page. The role is unknown unless the same saved page also contains a job destination for it.
- A rejected irrelevant link stays in the rejection list with `admitted` and `rejection_reason`. It enters the irrelevant-admitted numerator only when the listing batch admits it.
- The denominator is the saved listing body. Roles on later pages, behind “view all”, or beyond a truncated 5 MiB body are out of scope. A listing row with one visible role and a job destination can be confirmed from that listing. At most three later vacancy fetches check individual rows. A row that cannot be confirmed stays unknown.
- Browser-rendered titles are not the saved response. If the raw body has no vacancy links, the list is an extraction miss.
- Report organisation career pages and job boards separately. Do not average the seven sites. The organisation pages are Médecins Sans Frontières, the Global Partnership for Education, ICRC, the International Rescue Committee, and Oxfam GB. The boards are ReliefWeb and DevNetJobsIndia.
- An exact `/careers` or `/jobs` apply URL rejected as `root_careers_page` is a rejection of that URL. Child links on the page are judged on their own. An empty vacancy denominator is reported as none observed.

The sample has seven listing URLs. Two were already in `infra/seed.sql`. Five were supplied for this plan and are not repository records. Every URL is unconfirmed until its approved response is saved. Seed job rows under the first two sources are fixture URLs and are not ground truth. Copies of pages seen while choosing these targets are not the evaluation dataset.

| Site | Listing URL | Why it is included | Unconfirmed |
| --- | --- | --- | --- |
| Médecins Sans Frontières | `https://www.msf.org/careers` | Sample HTML source in `infra/seed.sql` | Whether the live page lists vacancies, and the URL shape |
| Global Partnership for Education | `https://www.globalpartnership.org/careers` | Sample HTML source in `infra/seed.sql`, status `pending_validation` | Same |
| ICRC | `https://careers.icrc.org/go/Global-Opportunities/8821501/` | User-supplied field-opportunities page. The supplied copy shows a search form, a “Loading...” list, and SAP session cookies | Whether the raw response contains vacancy links or only a script shell. The numeric segment is on the listing URL |
| International Rescue Committee | `https://careers.rescue.org/en/index.html` | User-supplied careers landing page. The supplied copy leads to search entry points and employee stories | Whether any individual vacancy link is in the raw HTML |
| ReliefWeb | `https://reliefweb.int/jobs` | User-supplied HTML jobs list, included as an aggregator. The supplied copy shows search, pagination, vacancies, and a tender | Vacancy URL shape. Do not fetch the RSS or API links on that page |
| Oxfam GB | `https://jobs.oxfam.org.uk/jobs/home/` | User-supplied careers home. The supplied copy shows search, category counts, and a short job list | Whether category and search links are individual vacancies, and the vacancy URL shape |
| DevNetJobsIndia | `https://www.devnetjobsindia.org/` | User-supplied job board. The supplied copy mixes job links, jobseeker profiles, membership links, tenders, and events. Some job links use `jobdescription.aspx?job_id=` | Whether the raw response contains those links. Under the current `family_key`, that query shape is not a numeric family. Profile, membership, tender, and event links are candidates for the irrelevant count |

The two fetch approvals were given and executed once. The procedure was:

1. Approve the exact listing URLs. These seven are the proposed set. Fetch each once through the local outbound fetch policy, with the existing timeout and 5 MiB cap. Do not use a browser. Save the response, final URL, status, content type, redirect chain, and fetch time outside the jobs database. Do not commit response bodies.
2. From each saved listing, propose at most three vacancy URLs visible in that response. Fetch those only after a second approval, and use them for ground truth only.

Do not refetch a page to fill a gap. Label it unknown. This measures the local tree, not the deployed backend. Do not write to the jobs database.

The per-site table records the listing extraction result, confirmed vacancies, the number admitted, both counts with denominators, extraction misses, each rejection with `admitted` and `rejection_reason`, and unknown cases with the reason. The evaluation is complete when all seven sites have that table, or when a shortfall is recorded because an approved response could not be saved. Completion is not a coverage percentage and does not retune admission.

#### Coverage evaluation results

Recorded 12 October 2026 from the local tree. Listing responses were fetched once at 19:31–19:32 UTC on 11 October 2026. Six vacancy pages were fetched once after that, the same day. Each request used the local outbound policy, the 30-second timeout, and the 5 MiB cap. No request redirected. Response bodies stay in gitignored `raw-html/career-coverage/` and were not committed. Nothing was written to the jobs database. This does not describe the deployed backend.

Each listing was passed to `extract_jobs_from_html` as the crawler would see it: the transfer bytes decoded as UTF-8, without content-encoding decompression. One `admit_batch` call with class `html` followed. Vacancy pages were ground truth only and were not added to those batches. Admission thresholds, extraction order, and admission predicates were not changed.

Organisation career pages:

| Site | Confirmed roles | Missed | Irrelevant admitted | Result |
| --- | --- | --- | --- | --- |
| Médecins Sans Frontières | 0 | 0/0 | 0/0 | HTTP 404, brotli body. No role could be labelled. Unknown. |
| Global Partnership for Education | 0 | 0/0 | 0/0 | HTTP 200, gzip body. The crawler text is not HTML. Unknown. |
| ICRC | 12 | 12/12 | 0/19 | All 12 were extracted and rejected with `no_qualifying_family`. Two other candidates were `root_careers_page`. |
| International Rescue Committee | 0 | 0/0 | 0/0 | HTTP 200, gzip body. The crawler text is not HTML. Unknown. |
| Oxfam GB | 6 | 6/6 | 0/12 | All 6 were extracted and rejected with `no_qualifying_family`. |

Three of the twelve ICRC roles and three of the six Oxfam roles were checked on their own saved pages. Each of those six pages shows the one expected role. The other confirmed rows come from a visible title and a job destination on the saved listing. ICRC also had 11 unlabelled listing links, and none were admitted.

Job boards:

| Site | Confirmed roles | Missed | Irrelevant admitted | Result |
| --- | --- | --- | --- | --- |
| ReliefWeb | 0 | 0/0 | 0/0 | HTTP 202 challenge page with no job links. Roles outside that body are unknown. |
| DevNetJobsIndia | 0 | 0/0 | 0/0 | HTTP 200, brotli body. The crawler text is not HTML. Unknown. |

No irrelevant page was admitted. These listing batches did not produce a repeated numeric family, a repeated UUID family, or a qualifying JSON-LD `job_posting`. On ICRC and Oxfam, each vacancy URL is its own family, so a title, location, or deadline does not admit it. That is the current ordinary-HTML rule.

The gzip and brotli responses are a measurement gap. They do not support a coverage claim for those four sites. Do not average the seven sites. The implementation contract for decoding and for the family-rule amendment is C1–C5 below. B3 stays a read-only identity audit and runs before C3. B3 does not answer coverage.

### Coverage implementation contract, C1–C5

Recorded 12 October 2026. C1 decoding is committed locally as `cd6d63c`. C2 labels, the B3 repository identity reading, and the narrowed C3 contract are recorded below. No C3 code is permitted until that implementation is separately approved. No fetch, database write, push, or deploy is part of this record.

C1–C5 sit after this evaluation and before any B3 code change. Track A stays independent. ReliefWeb HTML stays a challenge. Production crawls stay forbidden while B1 is undeployed. `canonical_hash`, plugins, AI order, Issue #4, and Issue #5 stay untouched. (Plugins and AI order amended on 27 October 2026, principle 3.) `apps/backend/scripts/diagnose_enrichment_bias.py` and `tests/test_link_heuristics.py` stay out of every commit.

| Order | Gate | Allowed work |
| --- | --- | --- |
| 1 | C1 preflight, approval, then decode | Response decoding only |
| 2 | C2 | Offline scoring and labels. Recorded. No admission change |
| 3 | B3 read-only audit | Repository identity facts recorded. Production keys are not verified. No identity code |
| 4 | C3 | Narrowed admission contract recorded. Implementation waits for its own approval |
| 5 | C4 | Reader integrated and deployed. Confirmation fetch re-scoped and not implemented |
| 6 | C5 | Six-site table, then stop |
| 7 | B4, then B5 | Unchanged |

#### C1. Decode the response

In `apps/backend/contracts/outbound.py`, decompress after the transfer is read and before `FetchResult` is returned. `gzip` and `deflate` use the standard library. `br` needs a brotli dependency, because the crawler already requests it and DevNetJobsIndia responded with it. Count decoded bytes while decoding. Stop at the same 5 MiB ceiling as the transfer cap. A body that exceeds that ceiling, or that claims an encoding and does not decode, raises `FetchError`. The extractor never sees compressed bytes or a partial page.

Tests are compressed fixtures in `apps/backend/tests/test_outbound_fetch.py`. No live network. This is a new gate, not a reopening of B1.

#### C2. Label the saved pages

Decompress the bodies already in `raw-html/career-coverage/`. Do not fetch. Run the current extractor and the current `admit_batch`. For every candidate record the title, apply URL, location, deadline, employment type, `admitted`, and `rejection_reason`.

Each of the seven extra ICRC candidates receives one recorded label: genuine, junk, or unknown. Unknown stays unknown. It is not treated as junk and not treated as a vacancy. C2 is complete when all seven labels are recorded. C3 does not start while any of the seven is unlabelled.

An unknown URL must not be newly admitted. If the C3 family rule or the structured-field rule would admit an unknown URL, C3 stops. The rule is narrowed, or that URL is later labelled genuine or junk.

Copy the decisive URL shapes into small fixtures under `apps/backend/tests/` as part of the C3 implementation, after that implementation is approved. This documentation record does not add those fixtures. The full saved pages stay investigation material. They do not become a test dependency.

#### C2 labels

Recorded 12 October 2026 from the saved bodies. Decoding used each row’s saved `content-encoding` and the C1 decoder. No fetch, admission edit, fixture, database write, or commit of response bodies.

The seven extra ICRC candidates are the extracted rows left after removing the 12 confirmed `/job/` role URLs and the two `root_careers_page` locale rows. All seven are junk. The label is ground truth. It does not replace the admission result. Each was rejected with `no_qualifying_family`, and location, deadline, and employment type were blank.

| Title | Apply URL | Label |
| --- | --- | --- |
| Open Jobs | `https://careers.icrc.org/go/All-Jobs/3807301/` | junk |
| How to Apply | `https://careers.icrc.org/content/application/?locale=en_GB` | junk |
| Opportunities and Benefits | `https://careers.icrc.org/content/opportunities-benefits/?locale=en_GB` | junk |
| local opportunities page | `https://careers.icrc.org/go/LOCAL-OPPORTUNITIES/9002901/` | junk |
| Our job categories | `https://careers.icrc.org/content/job-categories/?locale=en_GB` | junk |
| Before you apply | `https://careers.icrc.org/content/Prepare-Your-Application/?locale=en_GB` | junk |
| Our recruitment process | `https://careers.icrc.org/content/Our-Recruitment-Process/?locale=en_GB` | junk |

The evidence is the saved link text and destination path. Open Jobs and the local-opportunities URL are list pages. The other five are information pages. None is one role. None is unknown.

Eleven listing links stay a separate unlabelled set. They were not extracted as candidates: a `javascript:void(0)` control, a medical-standards PDF, five social profiles, the career newsletter, and three Google policy links. The bare `https://careers.icrc.org/` link is the locale root already counted in the two `root_careers_page` rows, not a twelfth unknown link.

The same pass left these findings in place. A later C3 result does not close them.

- The 12 confirmed ICRC roles and the 6 confirmed Oxfam roles were extracted and rejected with `no_qualifying_family`. On every one of those 18 listing rows, location, deadline, and employment type were blank. Place and date on the Oxfam cards are inside the title string, not in those fields.
- DevNetJobsIndia produced 150 candidates, all rejected with `no_qualifying_family`. Sixty-four `jobdescription.aspx?job_id=` rows and 46 `valuemembership.aspx` rows both have location and deadline. Thirty `myProfile.aspx` rows do not. Ten further rows are post, payment, advertising, event, and list controls.
- Global Partnership for Education decoded to HTML. The extractor returned no candidates. The page contains 11 role-titled links to other employers. That is an extraction miss.
- The International Rescue Committee decoded to a careers landing page. The extractor returned one candidate, “Jobs in Syria”, with no evidence fields. Search and Workday entry links were not candidates.
- Médecins Sans Frontières `/careers` remains the saved HTTP 404. `https://www.msf.org/jobs` has not been fetched.
- ReliefWeb remains the saved HTTP 202 challenge page.

C2 is complete for the seven labels. C3 does not start from the blanket rule below.

#### C3. Amend admission

Recorded 12 October 2026 from the reviewed B3 repository reading. This is the contract. It is not permission to change code. Implementation waits for its own approval. Fixtures are part of that implementation.

`destination_rejection` stays unchanged. Search, pagination, an exact careers or jobs root, and social links still fail first. The blanket rule stays withdrawn: a title plus a location, deadline, or employment type does not admit ordinary HTML when the destination is not a recognised vacancy. On the decoded DevNetJobsIndia listing that rule would admit 64 job-description rows and 46 membership rows.

Classification uses the destination path and URL structure, not the extracted title. One URL is enough. A repeated family is not required to recognise a vacancy shape.

1. Deny non-vacancy destinations before reading location, deadline, or employment type. Membership, profile, account, payment, advertising, and event-submission paths are rejected. The 46 `valuemembership.aspx` rows stay rejected even with a plausible title and populated fields. `myProfile.aspx` stays rejected. The seven junk ICRC destinations stay rejected: `/go/All-Jobs/…` and `/go/LOCAL-OPPORTUNITIES/…` are list pages, and the five `/content/…` URLs are information pages. `all-jobs` is not the token `jobs`.
2. Recognise a vacancy destination on one URL. A path segment in the existing vacancy tokens, followed by a numeric id, is one shape. For classification only, the slug between that token and the first numeric id collapses: `/job/pashto-interpreter/1425552433` is `job/{id}`, and `/jobs/vacancy/finance-manager-int11888/25150/description` is `jobs/vacancy/{id}/{rest}`. Trailing segments, including `description`, stay one `{rest}`. A numeric `job_id` query is the other shape, and only on a job-detail path. The observed eligible path is `jobdescription.aspx`. A path is not eligible merely because it was not denied. `job_id` does not override a non-vacancy path. A missing, empty, or non-numeric `job_id` does not qualify. No other query parameter creates a vacancy.
3. Read evidence second. A recognised vacancy destination with a title and a non-blank location, deadline, or employment type may be admitted. That is the positive case for the 64 `jobdescription.aspx?job_id=` rows. A place or date glued into the title string does not fill those fields.
4. A recognised vacancy destination with a title and blank location, deadline, and employment type is rejected with `thin_vacancy`. C3 does not fetch it and does not admit it. The 12 confirmed ICRC roles and the 6 confirmed Oxfam roles are this case. Admitting them is a later cascade result only if C4 supplies qualifying evidence. The six saved vacancy pages are the offline check for the six rows that were fetched. The other 12 confirmed rows have no saved detail page.
5. Keep identity untouched. Do not change `canonical_hash`, URL normalisation, either match key, the reference field, upsert behaviour, or the writer. Do not hash the collapsed family key. Do not pass `job_id` as the reference. The full apply URL remains the identity input. An unknown URL is not newly admitted.
6. Keep one admission batch. C3 does not add a detail fetch. C4, after its own approval, is the only confirmation fetch. It runs before that single `admit_batch`. An inconclusive confirmation is `detail_unconfirmed` and is not saved.

**Amendment to point 1, decided by the user on 7 November 2026 (ledger W-44), effective when the user explicitly approves merging this record (merged as PR #117, `d068259`, 7 November 2026).** On a vacancy destination whose path has a vacancy token followed, later, by a numeric id, the deny words are not read in the job's own title slug: the single path segment directly before or directly after the first numeric id after that token, when it has no dot, at least three words joined by hyphens, and at least one word that is not a deny word and not a page word (my, edit, view, manage, your). Every other segment, every page name, and every `job_id` address are still checked, so DevNetJobsIndia's `valuemembership.aspx` rows and `myProfile.aspx` stay rejected. Why: production rejected four real vacancies as `non_vacancy_destination` between 22 October and 2 November 2026, three at UNICEF (`/en-us/job/{id}/{slug}`, by "membership", "profile" and "payments") and one at Oxfam GB (`/jobs/vacancy/{slug}/{id}/description/`, by "advertisement"). Still rejected, recorded: title slugs written with underscores or joined words, ending in `.html`, or not next to the id. Still admitted if a row also has a location, deadline or contract type, recorded (independent review, 7 November 2026): a three-word slug that is a page rather than a title, such as `/vacancies/42/advertise-with-us`, a per-job action link next to the id (`report-this-advertisement`, `save-to-profile`, `renew-your-membership`), an event-submission slug (`event-submission-form`), a slug whose other word is only a number (`my-profile-2`) or joins pieces with underscores (`my_profile-edit-x`), and a year taken for the id (`/jobs/annual-membership-fees/2026`). The same class already passes on `main` for words that were never denied (`/jobs/123/share-this-job`). Admission's other steps are unchanged: a vacancy still needs its evidence (point 3) or is `thin_vacancy` (point 4).

The W-44 tests (`tests/test_link_admission.py`) admit the four real links with their fields and reject them as `thin_vacancy` without; they keep rejected a second slug next to the id, a two-word slug, a slug before the token, upper-case and empty-word page slugs, a dotted page name, and a path without a vacancy token and id. The implementation tests cover the positive case, `thin_vacancy` for the 18 confirmed listing rows, the seven junk ICRC candidates, the 46 membership rows with populated fields, profile and the other non-vacancy destinations, and a missing, empty, and non-numeric `job_id`.

**Amendment, decided by the user on 11 November 2026 (ledger W-55), effective when the user explicitly approves merging this record.** A platform reader's job card counts as a structured record, like a JSON-LD posting: a card a reader chosen by page structure reads (record class `reader_card`), with its title, a link on the listing's own site, and a non-blank location, deadline or contract type, is admitted although its link carries no job number. Why: UNICEF's new careers site (the "Sites" engine) links each job as `/jobs/{title-slug}`, so every card was rejected as `no_qualifying_family`. A card without any of the three is too thin, as a posting without them is. Destination rejections still apply first; the reader skips a card whose link leaves the listing's site or links to the listing itself, or that holds more than one title link. Rows without the reader's mark are judged as before.

**Amendment to point 2, decided by the agent under the user's plan approval of 3 December 2026 (growth §7 own-site volume unlock; independent plan review must-fixes taken the same day), effective when that admission pull request merges.** A vacancy destination is also recognised when, after a vacancy token, the **final** path segment is one of: a title-like slug (no denied extension other than `.html`/`.htm`, at least three hyphenated words, no UI hub word in those words); an employer code (`V-209`, `NA3125-DM-MOZ`); or a stem ending `_job_` + 3–8 digits (Helvetas). Segments strictly between that token and the final match may be only a pure numeric id or a short locale; a UI hub word in an intervening stem kills the shape. A single numeric `job_id` query also qualifies on an explicit detail-like path **segment** (`jobdescription`, `job-details`, `career`, `careers`, and the listed stems in code), not by raw path substring and not on a bare careers/jobs root (`/jobs?job_id=` stays non-shape for this rule). Evidence is still second: missing location, deadline, and employment type remain `thin_vacancy`. `family_key`, identity, destination rejection, pagination, and `_non_vacancy_path` (including the W-44 title-slug exemption, which still needs a numeric id beside the slug) are unchanged. Why: own-site Wave A probes of 2 December 2026 rejected real vacancy URLs as permanent `no_qualifying_family` (ACTED/WV AU/MdM slugs, AVSI codes, Helvetas `_job_N`, MicroSave `job_id` on `/career/job-details`) that job pages could not cure. Tests in `tests/test_link_admission.py` cover the positive thin/admitted cases and negatives (UI aspx/ashx, employer pages, PDFs, category/search hubs, jobseeker substring, bare `/jobs?job_id=`).

The Global Partnership for Education extraction miss, the International Rescue Committee landing link, the Médecins Sans Frontières `/careers` 404, and the ReliefWeb challenge stay explicit findings. A passing C3 does not close them.

#### C4. Confirm a thin row

This is the only allowed detail-page fetch beyond behaviour already in `crawl_source`, and only after C4’s own approval. It preserves the one-batch contract.

In `crawl_source`, after listing extraction and before the single `admit_batch`:

- Do not fetch a row that C3 would already admit. Fetch a row C3 rejected as `thin_vacancy`. Do not fetch a junk, membership, profile, or other non-vacancy rejection.
- Fetch each such row once, through the existing outbound client. The cap is 50 detail fetches for that one listing.
- HTTP 200 is not evidence. A description paragraph is not evidence. The detail page must produce a title plus a non-blank location, deadline, or employment type, or a JSON-LD `JobPosting` with one of those fields.
- A row that gains that evidence joins the same candidate list. The single `admit_batch` then decides it.
- A failed or inconclusive row is removed from that list and logged with the existing extraction logger as `detail_unconfirmed`. It is not passed to `save_jobs` and not written by any other path. There is no quarantine job table.
- Keep the UNICEF skip and the UNDP detail behaviour.

##### C4 reader

Recorded 13 October 2026 from the offline read of the six saved vacancy pages. This is the contract for how a later reader finds the fields the fetch rules already require. It is not permission to implement the reader, change `crawl_source`, replace the generic detail regex, fetch, log `detail_unconfirmed`, or write to the jobs database.

The six saved bodies showed a title plus a real location, deadline, or contract type. The generic branch in `enrich_job_from_detail_page` does not read those fields. On these pages its first match is script text: `= self.location;` for ICRC and `= url;` for Oxfam. Its closing-date pattern captures the word `Date:` from `Closing Date:`. Those strings are non-blank, so admission would treat them as evidence. The later integration replaces that generic regex. It does not leave the regex able to stamp a location before admission.

1. The reader accepts one HTML body and returns the title, location values, deadline, and employment-type values it finds. It does not fetch, write a database, log, or call the crawler.
2. It reads a JSON-LD `JobPosting` first: title, `jobLocation`, `validThrough`, and `employmentType`. A posting counts when it is the top-level object, an item in a top-level array, or an item in `@graph`. `@type` may be the string `JobPosting` or a list that contains that exact string. An `Organization`, `WebSite`, or other type is ignored. The reader does not walk `itemListElement` or any other container. A posting qualifies only when it has its own title and its own non-blank location, deadline, or employment type. A whitespace-only string, an empty array, and an empty object do not qualify. A `jobLocation` object becomes one location only from non-blank `addressLocality`, `addressRegion`, and `addressCountry`, or else a non-blank `name`, or else a non-blank `streetAddress`. A string `jobLocation` is kept as written. The reader does not turn the object into its Python text. `validThrough` and `employmentType` count only as non-blank strings, or as a list of those strings. A title that is blank after trimming does not qualify. Its description does not count. A qualifying posting is used whole: a missing field stays missing and is not filled from the visible labels. Several `JobPosting` objects stay several results, and each keeps its own title and its own fields. The reader does not pair the title of one with the location or deadline of another. Choosing which result matches the listing row waits for integration. A generic page title such as `Oxfam | Careers` does not substitute for the posting title.
3. When every `JobPosting` is absent, malformed, or short of a title plus one qualifying field, the visible-field read supplies the whole result. It reads label/value pairs outside `script` and `style`. The labels are `Location`, `Application Deadline`, `Closing Date`, `Contract type`, `Contract Type`, and `Type of Contract`. A contract-type value counts as employment-type evidence. Each allowed label is paired on its own. If the text is `Location: Afghanistan, various sites`, the value is the part after the colon. If the element is only the label, the value is the next sibling: a text node such as `Global Field Deployment.`, or, when that sibling is whitespace, the one following element, such as `06/11/2026`. The reader stops there. A repeated label keeps its own value. A value of `All`, a label with no sibling, and any date that is not one of these labels do not qualify. The title is the visible role heading. On the ICRC pages that heading is the `h1`, such as `Pashto Interpreter`. The document title `Pashto Interpreter Job Details | icrc` is not the role title. The visible read does not combine its fields with partial JSON-LD.
4. Multiple locations stay separate values. Pashto has `Geneva (GVA)` and `Afghanistan, various sites`. Burmese has `Myanmar` and `Global Deployment Option`. Choosing one stored location is a later integration decision. One non-blank qualifying field is enough to call the page confirmed.
5. Script assignments such as `= self.location;` and `= url;`, the bare value `Date:`, and the filter labels do not qualify.
6. Deadline and employment-type values stay as written on the page, including `06/11/2026` and `Max term contract`. This contract does not require date normalisation.
7. The six saved bodies are the later implementation’s offline proof. They stay gitignored. This recording does not add fixtures. Later committed tests use small excerpts: the script trap, one ICRC label/value pair, one Oxfam `JobPosting`, a malformed script beside a visible label, a description-only posting, and two postings whose fields stay paired.
8. **Amendment, decided by the user on 27 October 2026.** The visible-field read also takes a deadline from schema.org microdata: the `content` attribute of an `itemprop="validThrough"` element whose nearest `itemscope` is the page's only rendered `JobPosting` item (an `itemscope` element with an `itemtype` ending in `JobPosting`, not inside `script`, `style`, `noscript`, or `template`). That posting must be the page's own job: the visible role heading is inside it, or its own `itemprop="title"` equals the heading, so a "similar jobs" posting does not lend its deadline. The content must contain a digit, as a deadline names a day; `N/A` or a template placeholder does not count. Those values come after the visible labels' deadlines, so a visible label still wins. A page with two or more microdata postings gives none; a `validThrough` inside a nested item (a `Place`, or an unnamed `itemscope`), outside a posting, or carried only as text does not count. Like a visible label, a microdata deadline alone is enough to call the page confirmed (point 4), so a job-shaped link with only that deadline is admitted. Nothing else is read from microdata, and a qualifying JSON-LD posting is still used whole. The value stays as written (point 6). Reason: on 27 October 2026, 13 of ICRC's 14 live jobs had no deadline (Verified, read-only query). ICRC's interpreter pages show no deadline label, but carry `<meta itemprop="validThrough" content="Wed Jul 07 22:00:00 UTC 2027">`; on the three saved ICRC pages that date matches the deadline ICRC's listing shows for the same job (06/11/2026, 07/07/2027, 31/12/2027). Reading it needed `_parse_deadline` to stop cutting text at the "T" of "UTC" (ledger W-32).

Any new detail URL needs its own fetch approval.

##### C4 status

Recorded 18 October 2026.

PR #8 replaced the generic branch of `enrich_job_from_detail_page` with the reader. The UNICEF skip and the UNDP branch are unchanged. `apply_detail_reading` uses the reader only when it returns exactly one result. It fills a blank `location_raw`, `deadline`, or `employment_type` with the first non-blank value in reader order. It never writes the title, apply URL, or reference. Several results, an empty read, or a reader error leave the row unchanged.

The reader returns dates as written. In production the AI normaliser's local date parser reads a numeric date month-first, so ICRC's `06/11/2026` was stored as `2026-06-11`. Search hides a job whose deadline has passed. PR #9 passes a deadline the reader filled through the crawler's day-first `_parse_deadline` before the normaliser sees it. A value it cannot read stays as written, and the save step drops it. A deadline from the listing is not reparsed. The normaliser is unchanged; see the open findings below.

ICRC live check. Source `https://careers.icrc.org/go/Global-Opportunities/8821501/`, crawled 17 October 2026 at 14:22 and 18:40 UTC:

- 34 candidates, 14 saved, 20 rejected. No `thin_vacancy`.
- Every saved row is an ICRC `/job/{slug}/{id}` role with a location read from its page, such as `Afghanistan, various sites`. No row carries script text.
- First Aid and Pre-Hospital Emergency Care Delegate has the only deadline. The 18:40 crawl updated it from `2026-06-11` to `2026-11-06` through the normal update path. There was no manual database change.
- The 17 `no_qualifying_family` rejections are 11 `/content/…` information pages, 5 `/go/…` job lists, and one PDF. Two `root_careers_page` rows and one `social_profile` row complete the 20. None is a role. Both crawls rejected the same 17.
- The second crawl updated one row and inserted none.

AI credits are exhausted. In that state AI extraction fails and `crawl_source` falls back to the rule-based extractor, the one used in the offline evaluation. Render logs were not read to confirm which extractor produced these 34 candidates.

Re-scope of the confirmation fetch. `crawl_source` already fetches every detail page when a listing has 1–50 candidates and is not UNICEF, and the reader now reads those pages. A thin row from such a listing is rejected as `thin_vacancy`, not `detail_unconfirmed`. The confirmation fetch therefore adds work only for a listing above 50 candidates that is not UNDP or UNICEF, and for recording `detail_unconfirmed`. Its rules above still hold when it is built: thin rows only, a cap of 50, the existing outbound client, and one `admit_batch`. It is not implemented and needs its own approval.

**Amendment to C3 and C4, of 30 October 2026** (`growth-and-seo-plan.md`, section 4.3; the user delegated the choice to the agent; effective when the user explicitly approves merging that record). Implementation needs its own approval (ledger W-36, W-09, W-06).
- **Known jobs.** A listing row rejected as too thin, whose normalised apply link matches exactly one saved, not-suppressed job of the same source that is active or expired by absence, counts as that job seen; a job expired by a passed deadline is not matched. Today `persist_candidate` rejects any row that is not admitted and finds jobs by `canonical_hash` (`contracts/persist.py`), so this is a new, narrow observation path in the one writer that updates only `last_seen_at`. If more than one such row of the source has the link, nothing is observed. A new job still needs the full C3 evidence. Identity is unchanged (C3 point 5); an unknown URL is still not newly admitted on this rule.
- **Job pages for new jobs only.** A listing's job pages are opened for rows that are not yet saved, within a cap per crawl and in the one admission batch; rows beyond the cap are logged `detail_unconfirmed`, not saved, and read by a later crawl. This replaces reopening every job page of a 1–50 candidate listing on every crawl, and covers listings above 50.
- **Known jobs' pages,** within each crawl's budget: reopened when the job's deadline is within 3 days or has just passed, so an extension is caught, plus a slow rotation through all other known jobs.
- The UNICEF skip and the UNDP behaviour stay until platform readers replace them (ledger W-19).
- Built on 11 November 2026 (ledger W-36): the cap is 40 new pages and 10 saved jobs' pages a crawl, deadlines first; "near or just passed" is within 3 days of the run's day either side; each saved job's rotation turn comes once in seven crawls, and when more qualify than the cap the order's start moves on each crawl (each turn, for the rotation). "Too thin" covers a vacancy link without location, deadline or contract type and a structured posting from the listing without them: both a page can cure, and both may be observed. Rows with any other rejection are not opened, since no page can change it.
- Amended on 31 December 2026: the per-job confirmation check in contract §6 is a further allowed fetch, outside `admit_batch`, that reads a verdict only. Its expiry is the policy recorded in contract §6. The Known jobs observation path also matches jobs hidden only by that rule.

#### C5. Exit on the six sites

| Site | Done when |
| --- | --- |
| ICRC | 12 confirmed roles admitted, irrelevant links rejected |
| Oxfam GB | 6 confirmed roles admitted, category and search links rejected |
| DevNetJobsIndia | Decoded listing: each extracted row is admitted, rejected, or `detail_unconfirmed` |
| Global Partnership for Education | Same |
| International Rescue Committee | Same |
| Médecins Sans Frontières | One separately approved fetch of `https://www.msf.org/jobs`, then the same cascade. `/careers` remains the 404 already fetched |

A hold is not a saved job. A decoded page with no vacancy links is unsupported. ReliefWeb HTML stays out. Then stop. Later career links use this cascade and do not imply another rule change. B4 and B5 follow.

ICRC met its row on 17 October 2026; see C4 status. The Global Opportunities source does not cover ICRC's HQ, Local, or Graduates and Students lists. Each would be its own source.

#### Open findings after C4 integration

Recorded 18 October 2026. Each needs its own approval. None is part of C5.

- UNICEF detail pages are skipped. `crawl_source` skips detail enrichment for any `unicef.org` job. Its code comment marks the skip as temporary and gives HTTP 403 responses as the reason. No record of those responses was found, they predate the B1 client, and they have not been re-tested.
- The UNICEF listing plugin does not run. The orchestrator turns on `use_ai` whenever `OPENROUTER_API_KEY` is set, whether or not credits remain. AI extraction then fails, and `crawl_source` falls back to the rule-based extractor, not to the plugin registry. Plugins run only when AI is off. The UNICEF plugin reads location and deadline from the listing and parses its own deadlines to `YYYY-MM-DD`.
- `fetch_html` ignores `use_browser`. UNICEF is flagged for a browser. If its listing is built by script, the crawler receives less of it. That is not verified.
- Removing the OpenRouter key is not the UNICEF fix. It would move every HTML source to the plugin path, including the verified ICRC path.
- `_parse_deadline` reads a two-digit year forward under `PREFER_DATES_FROM: 'future'`. `03-Dec-25` becomes `2125-12-03`. This predates PR #8.
- `normalize_deadline` in the AI normaliser calls `dateparser` without `DATE_ORDER`, so a numeric date is read month-first. PR #9 keeps reader deadlines away from it. Other non-ISO deadlines can still reach it.

UNICEF order: run the UNICEF plugin offline on the saved December 2025 listing, then make one approved live request to one UNICEF detail page, then propose code.

#### UNICEF ingestion fix

Recorded 18 October 2026.

C3 stopped UNICEF ingestion. Its listing rows carried no location, deadline, or contract type, so from 15 October every UNICEF job was rejected as `thin_vacancy`. Crawls on 15, 17, and 18 October found 39 rows and inserted or updated none. Crawls on 8 and 12 October had inserted jobs under the earlier family rule. The C3 analysis had not been checked against the live UNICEF source.

PR #11 (`4947d44`) fixes it without changing admission. When AI extraction returns no jobs, times out, or errors, a UNICEF listing (host `unicef.org` or a subdomain) uses the UNICEF reader before the general reader. Every other source still goes to the general reader. The reader first reads `div.list-view--item` cards that hold exactly one `a.job-link`: title with whitespace collapsed, link, `span.location`, and `span.close-date`. A missing location or deadline is left out. The first row per `apply_url` is kept. If no cards are found, the reader's earlier strategies run unchanged. The earlier strategies missed 8 of the 20 saved jobs, because a card containing the word "programme" anywhere was excluded.

Live check, 18 October 2026 at 09:30 UTC: 20 found, 20 inserted, all with a location and a deadline between 20 and 31 October, no rejections, and no duplicate links. Offline, on the saved December 2025 page, the 16 stored titles from that crawl match the reader's identities exactly. The UNICEF detail-page skip and the AI-off plugin branch are unchanged.

The plugin registry cannot be built on `main`: `crawler/plugins/unesco.py` does not compile (`IndentationError`, line 161), and the registry catches only `ImportError`. The UNDP plugin also fails to import. PR #11 imports the UNICEF reader directly. The registry repair is open work, not part of C5. Superseded on 27 October 2026: the registry and its plugins are removed (PR #58, principle 3).

Still open for UNICEF: the crawler reads only page one of the listing (20 jobs), and rows from before the fix have no deadline, so search keeps showing them. See W-02, W-04, and W-06 in the progress ledger.

W-04, built 8 November 2026 as [PR #118](https://github.com/AidJobs/AidJobs/pull/118), merged as `49d3f51` and live-checked the same day: the first complete UNICEF crawl, 270 of 270 jobs in 4 pages (ledger W-04). Paging (PRs #13 and #14) still stopped at page 7, where UNICEF's CloudFront firewall challenges the seventh request. The reader is now the PageUp career-site reader, the platform the saved pages show: it is chosen by the job cards above on any address, and `_is_unicef_listing`, the old fallback strategies, and the plugin base are removed. From the first page's More Jobs link it asks for page one again at `page-items=100` (honoured by UNICEF on 7 November 2026, one approved request), then follows the site's own links, so 273 jobs take five requests counting `robots.txt`. Paging rules are unchanged; a bigger page that adds no jobs and ends the walk is partial. Completeness is stricter, from the independent review: a walk is complete only when it ran out of More Jobs links, followed every one it found, and read at least the site's own total. The offline comparison on the saved pages is identical to `main` except the two UNICEF sources. One manual crawl after the merge, with its pass criteria in the ledger, closes the paging part of W-04; it passed on 8 November 2026.

### B3. Identity and upsert audit

Read-only unless a preflight proves a specific defect. Do not change `canonical_hash` or assign a canonical key version.

#### B3 repository preflight

Recorded 12 October 2026 from the local tree. No production database was read. This is not proof of the keys stored on production rows, and it does not choose which algorithm wrote them.

The writer still has two keys. The match looks up both. A hit does not replace the stored key, and `canonical_hash` stays in the fields a match must not change. When `EXTRACTION_GLOBAL_HEURISTICS` is left at its default `true`, a new row stores algorithm B, an MD5 of the lowercased title, the normalised URL, and the reference. These HTML candidates do not set a reference. Algorithm A is an MD5 of the lowercased title and the apply URL as given. Normalisation lowercases the host, drops the fragment and a trailing slash, and drops only `utm_source`, `utm_medium`, `utm_campaign`, `utm_term`, `utm_content`, `fbclid`, `gclid`, `_ga`, `ref`, and `source`. `job_id`, `locale`, and `pagestamp` stay. The normalised URL is then lowercased.

Under algorithm B, with the same title, a trailing slash, a listed tracking parameter, and `Job_Id` versus `job_id` are the same identity. A `locale` or `pagestamp` parameter, a different parameter order, `www` versus a bare host, a different numeric `job_id`, an empty, missing, or non-numeric `job_id`, and a different title are not. `jobdescription.aspx?job_id=304752` is not the same identity as `valuemembership.aspx` or `myProfile.aspx`. Two ICRC `/job/{slug}/{id}` URLs with different ids are not the same identity. Algorithm A does not treat a trailing slash or a tracking parameter as the same URL. A row stored with algorithm A of the un-normalised URL would not match the normalised form.

The hash uses the full apply URL. C3’s collapsed family key is not an identity input. Distinct slugs and distinct `job_id` values stay distinct rows. C3 must not hash that family key and must not pass `job_id` as the reference.

A repeat of the same key follows the existing upsert. No match creates a row. A field change updates the row and leaves `canonical_hash` and `deleted_at` unchanged. No field change is unchanged and still advances `last_seen_at`. A suppressed row is `seen_again` and stays suppressed. Two different rows hit by the two keys write nothing. `/fix-undp-urls` still reaches `save_jobs` without `admit_batch`. The missing stamp makes `persist_candidate` reject that candidate before SQL. Leave that route unless a separate fix is approved. Removal decided by the user on 27 October 2026, inside PR B (security plan, stage 2, specification C10). Checked the same day: the route no longer reaches `save_jobs` at all, because it fails earlier on names that do not exist. Removed in [PR #60](https://github.com/AidJobs/AidJobs/pull/60), merged as `f4059f0` and live on 28 October 2026.

Exit: these repository facts. No identity redesign. Production deduplication remains unverified.

### B4. Failure and lifecycle audit

Read-only unless a preflight proves a specific defect.

Confirm failed, empty, partial, and successful crawls against the rules already shipped:

- `fail` and `failed` increment `consecutive_failures`, reset `consecutive_nochange`, and pause at five.
- `ok` and `warn` clear failures. Zero inserts on a healthy crawl are success.
- Crawl locks, scheduler caps, and concurrency limits stay as they are.
- Missing-job expiry stays disabled.
- A deadline does not hard-delete a job.
- A recrawl does not clear administrative suppression.

Do not define a trustworthy-crawl policy or a consecutive-missing threshold here. Expiry stays off until that policy is approved on its own.

Exit: each rule marked verified or defective. The parked HTML all-row-fail case stays parked.

#### B4 record, 6 November 2026

Read-only, from the repository at `260d11e`, its tests, and the production evidence in the ledger (W-05), with the counters read on 7 November 2026. Every rule holds; one defect sits beside rule 2.

1. **`fail` and `failed` increment `consecutive_failures`, reset `consecutive_nochange`, and pause at five: verified** (`orchestrator.py`, `_update_source`; `test_gate5_crawl_run.py`). Only an `active` source is paused, and a manual run of a paused source leaves it paused. Since PR #60 a timed-out run or an expired lock counts one failure; a first interruption counts none, a second in a row one (`test_crawl_ownership.py`, run in CI only, green on `260d11e`).
2. **`ok` and `warn` clear failures; zero inserts on a healthy crawl are success: verified.** Every status other than `fail` and `failed` counts as success. **Defect, for W-34 (fixed by it, PR #116, merged 7 November 2026 and seen live on 8 November: such a first page is `failed`, "Refused: …", counted, and the next run waits at least a day):** the HTML crawler accepts any 2xx first page (`simple_crawler.py`, "Accept any 2xx status"), so a challenge or empty page served with 202 (as AWS WAF serves UNICEF's page 7) gives `warn`, "No jobs found": failures are cleared and `consecutive_nochange` grows, so a blocked source is crawled less often and never paused. RSS and API require 200.
3. **Crawl locks, scheduler caps and concurrency: verified** as security stage 2 set them (PR #60): 3 crawls at once per process, up to 20 sources a round every 5 minutes, a 15-minute time limit, a 25-minute lock lifetime, recovery every 5 minutes.
4. **Missing-job expiry stays disabled: verified.** Nothing changes a job's `status` after its insert: the writer's update refuses `status` and the moderation columns (`contracts/persist.py`), and the only trigger is `jobs_tsv_trigger` (Verified, 26 October 2026).
5. **A deadline does not hard-delete a job: verified.** `cleanup_expired_jobs` answers `disabled` and the scheduler never calls it (`test_gate1_safety.py`); public search hides a past deadline. `scripts/delete_invalid_jobs.py`, run by hand and on no route, hard-deletes jobs with a zero quality score: recorded for removal.
6. **A recrawl does not clear administrative suppression: verified** (`contracts/upsert.py`, `seen_again`; `test_gate3_contracts.py`, `test_gate4_persist.py`); the rows hidden on 8 October stayed hidden (Verified).

Recorded for later steps; none changes these rules. The completeness report (`listing_complete`) goes to `extraction_logs` on its own connection, without the run's id, and is written even when every save failed; W-06 needs it on the run (`crawl_logs`, contract §5), written under the run's ownership. `warn` means a partial listing, an empty one, or some failed saves (W-39); `warn` still clears failures (B4 verified; kept). The health score counts only `ok` runs for display. **Amended by W-39 pull request 2:** the health `recommended_frequency` may only shorten the decision-13 base, and only before no-change and failure backoff; the old “|diff|>2 replace” that stretched UNICEF to about 5 days is removed. Soft low-health (+1 day) and REFUSAL_WAIT (24h) may only lengthen. Resuming a paused source keeps its failure count, so one more failure pauses it again; the Resume control shows that count. Restoring a deleted source leaves its jobs suppressed until the admin restores them. Read in production on 7 November 2026, read-only (ledger, W-05): every source at 0 failures and 0 in "NC"; the 4 November UNICEF crawl `warn` and partial at page 7, with its next run 4.55 days later; the other two sources on about 3 days.

### B5. Completion record

After B1 is implemented and B2, B3, and B4 are recorded:

- Run the relevant backend tests and the CI suite.
- Verify the deployed fetch policy separately from repository tests.
- Write what is verified, what is unverified, and what remains parked.

The crawler is complete for this plan only when the completion criteria below are marked. B5 does not start new features.

#### B5 record, 8 November 2026

Growth plan, step 4.4 (ledger W-10). Investigation, plan and deployed check approved by the user on 8 November 2026; no crawl was run and no job was written.

- **Tests:** CI green on `main` at `91831b2` (run 42466147328). Locally on Python 3.11.9: CI's Ruff list clean; CI's pytest list 1,313 passed, 4 skipped. The fetch-policy code is unchanged since PR #116 (`17e5a92`), so the deployed policy is the tested one.
- **Fetch paths:** HTML listing, paging and job pages, `robots.txt`, RSS, API, the admin source test, link validation and the extraction simulation all go through `contracts/outbound.py`. One live request does not: the geocoder (`core/geocoder.py`) sends each new job's location text to Nominatim with its own `httpx` client during crawls (a fixed host, 10-second timeout, no redirects followed, no size limit, the crawler's identity). It works: 507 of the 657 jobs created since 1 October 2026 have coordinates (ledger, W-27). The crawler calls no AI service (`enable_ai=False`); the AI client behind public search suggestions is not a crawler path. The public Find & Earn fetch is gone: the live backend answers 404.
- **Deployed check (Verified, 8 November 2026, 13:24 UTC):** the user signed in on production; the read-only guard allowed only `POST /api/admin/link-validation/validate` and was tested with dummy POSTs to a non-existent path; two requests with `use_cache: false`. Loopback, private, link-local, shared-space, unique-local, IPv4-mapped, `localhost` and `metadata.google.internal` addresses (9) answered "destination host is not permitted", port 8443 "destination port is not permitted", `ftp://` "URL scheme or host is not permitted", `file://` "Invalid URL format", none sent anywhere. On AidJobs' own Vercel site: `/api/healthz` "robots.txt forbids this address" (our `robots.txt` disallows `/api/`), `/v2` 200, and `http://…/v2` 200 after one redirect to `https`. The second request took 28 seconds for about six requests to one host, consistent with the 5-second spacing per host. Writes: the 15 rows of `link_validations`, a cache table no page reads, left in place; jobs, sources and crawl runs unchanged (read-only check afterwards).
- **Identity, seen live:** Vercel's CDN log shows the deployed backend's `GET /robots.txt` (13:24:29 UTC) and `HEAD /v2` (13:24:56 UTC) with User-Agent `AidJobsBot/1.0 (+mailto:aidjobz@gmail.com)` (the user, 8 November 2026; Verified).
- **Not checkable without a crawl:** the response-size limit (link validation reads no body), read timeouts, and the pinning of DNS answers (it needs a server we control). These stand on the tests, with one production case: the UNICEF page that timed out on 19 October 2026 was recorded as a failure and changed no job.
- **Result** (each line marked in the ledger, "Completion criteria"): the first line is met for every path except the geocoder, and stays open until Nominatim is replaced by the offline country lookup with W-37 (growth plan, sections 4.2 and 4.4), as decided by the user on 8 November 2026. That replacement merged as PR #124 and was live-checked on 9 November 2026 by the user's crawls of the three sources: no line naming Nominatim or geocoding in the Render log of that hour, and every job seen stored with the offline reading (ledger, W-37). The line is met. Timeouts and size limits are met in the code and tests and checked live for timeouts only. Admission is verified live for the three live sources; other sites are established as they are added (W-40). The other lines are met. The reader interface and Gate 8 may start, since B5 is recorded ("After this plan").

## Completion criteria

- Every live fetch path uses the outbound policy, including redirects and DNS, and fails closed when it cannot.
- Timeouts and response-size limits are enforced on those paths.
- Genuine vacancies are admitted and obvious junk is rejected. Until the narrowed C3 contract is verified, that means the current Gate 11 rules. The withdrawn blanket structured-field rule is not that amendment. After the narrowed contract is verified, the completion line means that contract.
- HTML, RSS, and API use the same admission and persistence contract.
- Job identity is unchanged, upserts stay on the one writer, and suppression survives recrawl.
- Failed or partial crawls cannot expire or delete jobs.
- Adapter persistence failures are counted, and RSS/API save failures are not swallowed.
- A search-projection failure does not undo a PostgreSQL commit.
- The relevant tests pass, and the fetch-policy behaviour is checked on the deployed backend.

## After this plan

Only then: extract remaining stages from `SimpleCrawler`, consolidate normalisation, complete the Organisation model, remove verified legacy paths, and make the separate search-architecture decision.

**Amendment of 30 October 2026** (`growth-and-seo-plan.md`, sections 4.1, 6, and 7; part of the order the user asked the agent to choose; effective when the user explicitly approves merging that record): the reader interface (one interface for every reader, ledger W-35) and the Organisation model (Gate 8) may start once B4 and B5 are recorded. C5's remaining sites (ledger W-08) no longer gate them; those sites are handled through the employer survey (W-31) and the admin's add-source flow (W-40). Every change still follows contract §11, one stage at a time with today's output proven unchanged.

Discovery Fabric remains later: Scout, Mapper, Frontier, Source Profiles, and Drift Detection.

## Do not divert into

- A Meilisearch reindex or projection repair from inside a crawler gate.
- A second pass over the fetchers just for timeouts or size limits.
- More production crawls before B1 is deployed.
- Raising admission thresholds to make a fixture pass.
- An identity, canonical-key, or expiry redesign.
- A new normalisation stage.
- Playwright or broader AI extraction. Detail-page fetching stays limited to the behaviour already in `crawl_source` until C4 is separately approved. C4 is the only added detail fetch, and it stays inside the one `admit_batch`. Amended on 30 October 2026: detail fetching follows the C3 and C4 amendment under "C4 status" when its implementation is approved; the expiry policy is the one recorded in contract §6 on that date, not a redesign. Amended on 31 December 2026: the per-job confirmation check in contract §6 is a further allowed fetch, outside `admit_batch`, that reads a verdict only. Its expiry is the policy recorded in contract §6. The Known jobs observation path also matches jobs hidden only by that rule.
- Issue #4 test-suite cleanup, except where a crawler gate needs a test it directly owns.
- The two unrelated local files recorded under B1: `apps/backend/scripts/diagnose_enrichment_bias.py` and `tests/test_link_heuristics.py`. Leave their Pyright-ignore diffs untouched and out of every crawler commit.
