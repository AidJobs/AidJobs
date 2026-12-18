<!-- Archived from progress-ledger.md lines 760–792 (T7-01b). -->
<!-- Former ## Gate status and ## Completion criteria. -->

## Gate status

| Gate | Status | What is left |
| --- | --- | --- |
| Track A, Meilisearch investigation | Not started | The whole investigation. Independent of the crawler gates |
| B1, outbound fetch policy | Done, deployed, and checked on the deployed backend (B5, 8 November 2026) | None |
| B2, extraction and admission audit | Recorded | None |
| B3, identity and upsert audit | Recorded from the repository | Production keys are not verified. No identity change is planned |
| B4, failure and lifecycle audit | Recorded, 6 November 2026, from the repository (crawler plan, "B4 record") | None. Every rule verified; one defect beside rule 2 (a challenged or empty 2xx first page clears failures) is fixed by W-34 (PR #116, merged 7 November 2026; live on 8 November 2026, UNICEF's 202 challenge stopped the crawl unretried and moved its next run a day or more away); the completeness record's place goes to W-06; the scheduling findings to W-39. The production counters were read on 7 November 2026 and agree (W-05) |
| B5, completion record | Recorded, 8 November 2026 (crawler plan, "B5 record"; W-10) | None. The last completion line, the geocoder's Nominatim requests outside the fetch policy, is met since W-37's first pull request (PR #124) was merged and live-checked on 9 November 2026 |
| C1, decode responses | Done and deployed | None |
| C2, labels | Recorded | None |
| C3, admission amendment | Done and deployed | None. Its UNICEF regression was fixed by PR #11 |
| C4, reader | Done and deployed (PR #8, #9) | None |
| C4, confirmation fetch | Re-scoped, not built | Only listings above 50 candidates, plus `detail_unconfirmed` logging (W-09) |
| C5, six sites | ICRC met; Oxfam met apart from glued titles (W-24) | DevNetJobsIndia, Global Partnership for Education, International Rescue Committee, Médecins Sans Frontières (W-08). UNICEF is read completely since W-04 (8 November 2026) |

## Completion criteria

From the crawler plan. The crawler plan is complete only when every line is met.

| Criterion | Status |
| --- | --- |
| Every live fetch path uses the outbound policy, including redirects and DNS, and fails closed | **Met, 9 November 2026.** Every crawl, admin and `robots.txt` request uses the policy (Repository; on the deployed backend, refused addresses, ports and schemes, `robots.txt` and a redirect, Verified 8 November 2026, B5 record). The geocoder's Nominatim requests, the last path outside it, are gone: replaced by the offline country lookup (PR #124); after the user's crawls of 9 November 2026 the Render log of that hour holds no line naming Nominatim or geocoding (Verified, W-37) |
| Timeouts and response-size limits are enforced | Met in the code and tests (B1; the shared fetch policy's gaps, PR #88). Live: a timed-out UNICEF page on 19 October 2026 failed closed. The size limit is not checkable without a crawl |
| Genuine vacancies admitted, obvious junk rejected | Met for the live sources: verified live for ICRC, UNICEF (complete since W-04) and Oxfam GB. Other sites are established as they are added (W-40) |
| HTML, RSS, and API use the same admission and persistence contract | Repository (Gate 11) |
| Identity unchanged, one writer, suppression survives recrawl | Repository (B3). Live: no duplicate links after the UNICEF and ICRC crawls |
| Failed or partial crawls cannot expire or delete jobs | Repository. Live: the failed UNICEF crawl on 18 October changed no jobs |
| Adapter persistence failures counted; RSS/API save failures not swallowed | Repository (`28b9efc`). The HTML all-rows-fail case is fixed in PR #60 (`f4059f0`): such a crawl is recorded `fail`. Issue #5 closed on 29 October 2026 |
| A search-projection failure does not undo a PostgreSQL commit | Repository (Gate 7 test) |
| Relevant tests pass, and the fetch policy is checked on the deployed backend | Met, 8 November 2026: CI green on `91831b2`; locally 1,313 passed, 4 skipped; the deployed check in the crawler plan's B5 record |

