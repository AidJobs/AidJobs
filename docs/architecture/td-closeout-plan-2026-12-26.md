# Tech-debt close-out plan (26 December 2026)

**Status:** Owner approved on 26 December 2026. The owner agreed with every recommendation in the control room's 26 December review, including the two new decisions in section 2.

**Basis:**
- Step 1 live server measure and add-on agents A–E, read-only, 26 December 2026.
- Three read-only scale reviews by the control room (backend serving path, website requests, crawler), with key claims checked against code at `2b3c5d91`.

**Goal:** before the next employer wave, AidJobs must stay fast, fresh and efficient at 1,000+ employers and 25,000+ jobs on the current server. It should do only the work that something real requires: no repeated requests, no whole rebuilds when only part changed. And it should stay simple: no second server, no queue product, no extra cache service, no rewrite.

## 1. What the measurement proved

- **Memory and server:**
  - Two backend programs fit on the current 2 GB server, with about 1 GB to spare today and about 500 MB to spare at 25,000 jobs (estimate; the synthetic test P-1 confirms it, and on 31 December 2026 projected about 700 MB to spare).
  - Keep the current server: Lightsail Small 2 GB, USD 12 a month. Fallback, only if P-1 says so: Medium 4 GB, USD 24 a month.
- **Catalogue revalidate hook (#598):** found and working, 361 of 362 calls answered 200. Record it as found.
- **T6-05 12h/48h leftover:** closed. It is replaced by the 26 December Amplify cache check: pages are prerendered with `s-maxage=21600`, served from Amplify's stored copy, and CloudFront shows no edge Hit.
- **Live faults:**
  1. The daily crawl-health mail has been refused (HTTP 403) every day since at least 19 December.
  2. The paused-source retry fails on every scheduler loop (`uuid = text`).
  3. The website's own server requests were refused 138 times (429).
- **Waste that multiplies with growth:**
  - False "updated" results.
  - A row rewrite for every unchanged job on every crawl.
  - Every catalogue pass reads and hashes every description and rebuilds the whole index and catalogue.
  - Every restart re-reads every description (95 s now, about 15 minutes at 25,000 jobs).
  - The website refresh hook marks every landing page stale, about 50 times a day.
  - Repeated detail downloads (Oracle, Cornerstone, UNDP, Greenhouse).
  - One database connection per query.
  - The scheduler scores every due source every loop, then always sleeps 300 s.
  - Crawl cadence is driven by updates rather than new jobs.
  - The Google notice queue grows without limit.
- **Not problems** (removed from the list): Greenhouse detail re-fetch of saved jobs, Workday boards over 480 jobs (live boards have 78 and 16), the 40-page own-site cap.
- **Throughput:** today's design keeps about 600–900 sources fresh daily. After this plan, the target is 1,000+ sources and 25,000 jobs.

## 2. Owner decisions (26 December 2026)

1. Keep the 2 GB server. Close T6-05's leftover. Record the revalidate hook as found.
2. Fix the paused-source retry first (Q-2). The one eligible paused source gets retried once, which is the designed behaviour.
3. Investigate the daily-mail 403, read-only, before the split.
4. Investigate and fix the 429 bursts (Q-1).
5. Keep the 8 recent ops scripts: `backfill_advert_language`, `backfill_remote_modality`, `backfill_work_modality`, `export_work_modality_sample`, `measure_us_nonprofit_share`, `set_source_org_types`, `offline_crawl_compare`, `generate_cookie_secret`.
6. Admin controls that do nothing: remove them, do not relabel.
7. Keep all ten empty personal-data tables and `takedowns`. Any drop is a separate database write with its own approval.
8. Workday budget change: parked until a US Workday board over 400 jobs is onboarded. Its 600-job test fixture is still written (T-1).
9. **New:** landing pages refresh only when their own jobs change (R-2).
10. **New:** public search answers may be cached at the edge for about 1 minute (W1).
11. **Not now:** more than one crawl at a time, conditional ("has this changed?") requests to job sites, trimming in-memory copies. Each is revisited only if P-1 or live measurement shows the need.

## 3. Rules for every change

- One branch and one PR per change, each in its own clean worktree from the current `origin/main`. Up to four builds may run at once inside the one execution chat, only in different file lanes (section 5).
- Tests first. Any test that reads source as text becomes a behaviour test before the code it reads moves.
- Every non-docs PR gets an independent review before it is handed over.
- Production takes one merge at a time. The owner names the head commit for each merge.
- After each merge, confirm:
  - the Amplify `aidjobs-frontend` row with the squash SHA (and no app2 row);
  - for backend paths, the Lightsail deploy and healthz `git_sha` equal to the squash SHA.
  - Run that PR's live check.
- **Separate named production approval** is required, on top of the merge approval, for:
  - every migration that changes the production database (S-2, C-1, C-3, R-3);
  - the cutover (S-5), at a quiet time;
  - any change to the server's settings file (mail fix, setting removals);
  - any data write or backfill.
- Never merge or restart the backend near midnight UTC, or on Sunday 09:45–10:30 IST (the weekly backup). Never open a local tunnel on port 15432.
- A PR that edits the CI test lists in `ci.yml` is rebased right before its merge.
- No crawl trigger, reindex, jobs-database write, host delete or secret printing unless the step names it.
- Never stage `apps/backend/scripts/diagnose_enrichment_bias.py` or `tests/test_link_heuristics.py` (D-13).
- Results are recorded in the next docs catch-up PR (one after each wave), never in a PR of their own.

## 4. The changes, in waves

### Wave 0: record and investigate (now)

- **DOC-1, docs only:**
  - Add this plan as `docs/architecture/td-closeout-plan-2026-12-26.md`.
  - Record the Step 1 results (section 1) and the owner decisions (section 2).
  - Record #612: tip `2b3c5d91`, Amplify `hvrit098mi`, no app2 row.
  - Update `debt-register.md`, `progress-ledger.md` (Now / Then next), `current-state.md` and `AGENTS.md`.
  - Mark T6-05's leftover closed, the revalidate hook found, and the T6-18 Greenhouse / Workday / 40-page rows "not a problem".
- **INV-1, read-only:** why the mail provider refuses the daily crawl-health mail (HTTP 403). Check:
  - the sender address and domain against the provider's verified domains;
  - the key's permission scope (by name and length only);
  - the recipient rules;
  - why the PC backup alert (same provider) arrived on 20 December while the server mail did not.

  Output: the cause, and the smallest fix. If the fix is a server setting, it needs its own approval.

### Wave 1: quick fixes (build in parallel; merge in this order)

- **Q-2, paused retry.** In `orchestrator.py`:
  - Cast ids correctly (`ANY(%s::uuid[])`).
  - On retry, set failures so that one more failure pauses the source again, instead of resetting to 0.

  Tests: the executed SQL, and re-pause after one failure. Live check: zero "Paused-retry error" lines; the one eligible source activated once.
- **Q-1, rate limits.**
  - Give the website's trusted bucket (`website:*`) the website limit (600 a minute) on `/api/search/query`, `/api/public/landings` and `/api/public/landings/{kind}/{slug}`. Visitors keep 120.
  - Add a 429 handler that logs the bucket type (visitor, website or direct) and the path, but not the address.
  - Add a visitor rate limit and `Cache-Control: public, max-age=60, s-maxage=300` to `/api/jobs/{id}` and `/api/jobs/{id}/public`.
  - Frontend: log once at runtime if `AIDJOBS_EDGE_RATE_SECRET` is missing.

  Tests: per-bucket limits; the handler log; the job route headers. Live check: no website-bucket 429 over 48 hours; bucket types visible in the log.
- **Q-3, false updates.**
  - Log which compared fields changed on each update (former L2-1).
  - Stop recalculating or comparing description-derived fields (`work_modality`, `advert_language`, country guessed from title/description) when the candidate has no full description or is `page_not_read`. Keep the stored values.

  Tests: a listing-only crawl of saved jobs gives 0 updates; a real title change still gives 1. Live check: the next British Council, Plan, EBRD and UN crawls show 0 false updates; the field log names any remaining churn.
- **Q-4, mail fix.** The smallest fix from INV-1, with its own approval if it is a server setting. Live check: the next daily mail is delivered.
- **Q-5, warm restart.** At the end of each facts pass, save the title-facts cache and digests to `AIDJOBS_DATA_DIR` with a facts-rules version key, and load them at startup so the first pass is incremental. A version mismatch or a corrupt file means a full rebuild. Files: `app/title_facts_cache.py` only.

  Tests: load/save; version mismatch; corrupt file. Live check: the startup pass takes seconds instead of 95 s. This also makes every later restart in this plan cheap.
- **T-1, tests only.** Agent E's missing tests for `orchestrator.py` and `simple_crawler.py`:
  - scheduling math;
  - `_due_sources`;
  - `_get_db_conn`;
  - crawl paths;
  - extraction rules;
  - the Greenhouse, Workday-600 and own-site fixtures.

  No source change.

### Wave 2: separate crawling from the website (lane S)

- **S-1, connection reuse (T6-15).** Inside the existing `db_connect` wrapper, a small thread-safe pool, so call sites do not change. Budgets: public, crawler and catalogue. Connection parameters are cached once. Tests: reuse, budget exhaustion, close-returns-to-pool, rollback on return. Live check: database logins per day drop sharply; zero wait timeouts.
- **S-2, the safety tables.**
  - A migration for `scheduler_lease`, the catalogue signal table and `crawl_requests` (production approval).
  - The lease guard in `orchestrator.start()`.
  - A file lock on the Google state file.

  No behaviour change while the role is `all`.
- **S-3, role and signals.** `AIDJOBS_PROCESS_ROLE` = `all` / `web` / `crawler` (default `all`). Acceptance checks:
  - The crawler role only writes signal rows (a changed flag plus expired ids) and never imports or runs the index, catalogue or facts caches.
  - The web role alone runs the catalogue pass, `drop_ids` and the revalidate hook, and refuses to start the scheduler.
  - Admin crawl-now goes to `crawl_requests`.
  - `/crawl/status` reads the database (real slots; absorbs T3-08's wrong status).
- **S-4, crawl program.** `crawl_worker.py`: request consumer, heartbeat, stop handling.
- **S-5, cutover.**
  - The `aidjobs-crawler.service` unit.
  - The website unit set to role `web`, with memory caps (about 800 MB website, about 500 MB crawler), alarms and a crawler stop timeout.
  - Deploy, sync and bootstrap scripts updated for both units.

  Needs its own approval and a quiet time. Undo: disable the crawler unit, set the role back to `all`, restart. Live checks:
  - both units active;
  - the lease held by the crawler;
  - a crawl followed by a website pass and a revalidate 200;
  - memory per unit;
  - next day, the daily pass ran exactly once.
- **S-6, Google notices.** Expire or cap delete notices; one connection for both id lists; cache the access token for about 55 minutes.

### Wave 2, in parallel: the crawler does only real work (lane C)

- **C-1, index.**
  - A migration adding an index on `jobs.source_id` (production approval).
  - The page-plan query returns "description is blank" instead of reading the description.
- **C-2, typed ids.** `source_health.py` compares ids as UUIDs, not text.
- **C-3, one "seen" write.**
  - One bulk read per source (id, hash, digest of the compared fields), compared in Python.
  - One `UPDATE … WHERE id = ANY(...)` for sightings.
  - A migration so the search-text trigger fires only on `UPDATE OF title, org_name, description_snippet, mission_tags` (production approval).

  Equality test: the same rows as today for new, updated, unchanged and returning jobs.
- **C-4, fewer detail downloads.**
  - Oracle and Cornerstone skip saved jobs, with three safeguards:
    - skipped saved jobs count as read, so the listing stays complete for absence expiry;
    - the listing description never overwrites a stored full description;
    - the stored title is kept, so identity does not change.
  - UNDP uses the normal page plan.
  - Greenhouse skips jobs already saved with a posting date.

  Live check: Project Hope crawl seconds instead of about 200 s; descriptions unchanged.
- **C-5, quieter logging and storage.** Log only rejects not seen before, in one batch insert. Store raw HTML only when the listing changed.

  **After S-5** (these files move to the crawl program):
- **C-6, scheduler.** Pick due sources and their order in SQL; wake at the next due time; skip the sleep when a backlog exists.
- **C-7, daily pass and mail as their own timed tasks.** The daily pass runs at about 00:00 UTC; shelf probes are not repeated every loop. Done in #660 `72ca124c` (30 December 2026): the pass runs at 00:01 UTC and on startup.
- **C-8, cadence by new jobs.** The crawl interval follows the recent rate of new jobs per source, clamped to between 6 hours and 14 days, instead of counting updates. **Owner decision, 30 December 2026:** this replaces the adaptive rules of decision 13 (W-39). The rate comes from inserted jobs over the last 14 days of ok and warn listing crawls, without the source's first crawl; the interval is the time expected for one new job, at least 6 hours and at most 3 days with open jobs (so D-7's 7-day unread rule cannot hide them) or 14 days with none. The org-type default applies under 3 days of history, and a custom `crawl_frequency_days` stays the interval. **Amended by the owner on the evening of 30 December 2026** (`job-freshness-decisions-2026-12-30.md`, decision 1): every source with jobs is crawled at least every 3 days; a custom `crawl_frequency_days` is capped at 3 days while the source has jobs; jobs hidden by D-7 count as jobs for scheduling. The 29 active sources with a custom 7 days, all added on 6–7 December with no recorded reason, move to Auto; the write itself needed its own approval. Done in #659 `cabbd4f1` (31 December 2026); the write was approved and run that night (appendix of that file).

### Wave 3: search refreshes only what changed (lane R; after S-3, because it shares `catalogue_rebuild.py`)

- **R-1, skip unchanged passes (former L2-4).** A catalogue fingerprint over id, card fields and facts digest (excluding `last_seen_at`). If it is unchanged, there is no swap and no hook. No hook on a startup pass whose data did not change.
- **R-2, targeted refresh (owner decision 9).**
  - The backend sends only the changed landing paths.
  - The website tags each landing fetch per page and revalidates only those, plus home and the sitemaps only when their content changed.
  - The landing detail fetch no longer carries the catalogue-wide tag.
- **R-3, change-only rebuild.**
  - A migration adding a content digest written when the crawler saves a job (production approval).
  - The pass selects changed ids, plus an id-only query for removed jobs, instead of hashing every description.
  - The index and catalogue update only changed and removed ids, and compute hubs and country once per job.

  Equality test: the incremental result equals a full rebuild.
- **R-4, sitemap.** Keep one sorted open-job list per index version; each child sitemap fetches only its own range.

### Wave 3, in parallel: website (lane W; frontend only)

- **W1, edge caching (owner decision 10).** First confirm that the Amplify CloudFront cache key includes the query string and excludes cookies. Then:
  - the public search proxy sends `Cache-Control: public, s-maxage=60, stale-while-revalidate=300` for requests without free text;
  - the home page skips its soft refresh when the server seed is under about 10 minutes old.

### Deletions (lane X; one small PR each; never touching lane S, C or R files until named)

- **X-1:** unused AI modules (6 `core/` files).
- **X-2:** Meilisearch part 1 (not `crawler_admin.py`), together with T8-11.
- **X-3:** old enrichment. Not `diagnose_enrichment_bias.py`.
- **X-4:** dormant extractor part 1 (`pipeline/`; keep `rollout_config.py`).
- **X-5:** unused website pieces. Keep `flags/*.svg`.
- **X-6:** unreferenced scripts, notes and packages. Keep the 8 ops scripts and the D-13 files.
- **X-7 (after S-5):** `main.py` / `crawler_admin.py` cleanup:
  - the dead routers and handlers (Meilisearch, robots, policies, link validation, observability);
  - the admin controls that do nothing (removed);
  - `/api/capabilities`, the facets route, the old SQL search route, `/_internal`, `pipeline_api.py`.
  - Keep `/api/db/status` (an outside uptime monitor calls it).

  Because of the router trap, router objects go only in this PR.
- **X-8 (after C-3/C-4):** the dead hooks in `simple_crawler.py`; `metrics.py` together with `prometheus-client`; `EXTRACTION_GLOBAL_HEURISTICS` made a constant. Done in #650: the constant `True` in `contracts/identity.py`.
- **Host setting removals** (`EXTRACTION_USE_STORAGE`, `EXTRACTION_SMOKE_LIMIT`, `INTERNAL_API_KEY`): a later host step with its own approval.

### Wave 4: prove it holds (before the employer wave)

- **P-1, synthetic scale test (G4).** 3,000, 10,000 and 25,000 fake jobs, no database needed. Measure:
  - index and catalogue pass time;
  - memory per job and the peak during a pass;
  - search and facets latency;
  - sitemap build;
  - restart warm-up.

  Pass mark: website program under about 800 MB at 25,000 jobs, and pass time under a few seconds. If it fails, trim in-memory copies or take the 4 GB fallback, with owner approval.

  **30 December 2026:** the owner set the pass mark as under 800 MB and a change-only pass under 5 seconds, and allowed a throwaway local PostgreSQL database.

  Result (30–31 December 2026; harness in #663, merged 31 December 2026): **fail at 25,000 jobs on pass time; memory passes.** Projected memory about 630–670 MB; change-only pass for 37 changed jobs 8.4 s conservative / 5.6 s central. Neither trimming nor the 4 GB server fixes pass time. Details: `job-freshness-decisions-2026-12-30.md`.

  **Owner decision, 31 December 2026:** keep the 2 GB server. Before the catalogue reaches 10,000 jobs, make the remaining whole-catalogue steps of the pass incremental and confirm with the harness. The R-3 backfill moves to that same step. Neither is built now.
- **P-2, live check after waves 1–3.** Same method as Step 1. Compare against the 26 December baseline:
  - crawls per day;
  - false updates;
  - database logins;
  - passes and hooks per day;
  - restart time;
  - 429s;
  - latency.

### Wave 5: split the big crawler files (lane F; after lanes S and C)

- `simple_crawler.py`: pure functions, then page walks, then extraction rules, then saving, then `crawl_source` (two parts).
- `orchestrator.py` into an `orchestration/` package: pure scheduling, then due-source selection, then the database connection, then the daily jobs, then the loops, then lock/finish/recovery last, with independent review in an isolated clone.
- Same behaviour, no new features, one PR each. Patches in tests are repointed in the same PR.

### Then: the employer wave

- Bulk onboarding (T6-20) if the list is large.
- Add the lined-up organisations in batches.
- Watch the P-2 numbers, then work toward the 3,000-job gate.
- Revisit "not now" items only if the measurements ask for them: more than one crawl at a time on different hosts, conditional requests, in-memory trimming.

## 5. Lanes (which files each lane may edit)

| Lane | Owns | Starts |
|---|---|---|
| Q / T | Q-1: `main.py` limits, `rate_limit.py`, frontend `edgeRateHeaders.ts`. Q-2: `orchestrator.py` retry. Q-3: `contracts/persist.py`, the derived-field helpers, the `simple_crawler.py` summary line. Q-5: `title_facts_cache.py`. T-1: new test files and `ci.yml` lists | Now |
| S | `main.py` (startup and role), `orchestrator.py`, `catalogue_rebuild.py` (signal writer), `crawler_admin.py`, `search_indexing.py`, `db_connect.py`, `infra/lightsail/*`, the deploy scripts, new `crawl_worker.py` | After Q-1 and Q-2 merge |
| C | `contracts/persist.py`, `readers.py`, `api_crawler.py`, `oracle.py`, `cornerstone.py`, `job_pages.py`, `source_health.py`, `admission.py`, `extraction_logger.py`, `html_storage.py`, new migrations. C-6 to C-8 take `orchestrator.py` after S-5 | C-1 and C-2 now; C-3 after Q-3 |
| R | `catalogue_rebuild.py`, `title_facts_cache.py`, `landings.py`, `public_search_index.py`, the frontend revalidate route and landing fetch tags, sitemap files | After S-3 |
| W | Frontend proxy and the home discovery hook | After Q-1 |
| X | As listed per PR | X-1 now; the rest as listed |
| F | `simple_crawler.py`, `orchestrator.py` | After lanes S and C finish |

## 6. Suggested merge queue (one at a time)

### Order of 31 December 2026

This order replaces the order of 30 December below. The approval rules in section 3 still apply. Details: `job-freshness-decisions-2026-12-30.md` and `per-job-check-trial-2026-12-30.md`.

**Owner decisions, 31 December 2026**

1. **P-1:** keep the 2 GB server. Before the catalogue reaches 10,000 jobs, make the remaining whole-catalogue steps of the pass incremental and confirm with the harness. The R-3 backfill moves to that same step. Neither is built now.
2. **Per-job rule:** the recommendations in section 7.1 and all six in section 10 of `per-job-check-trial-2026-12-30.md` are accepted, including that jobs on refusing or tightly capped hosts count as can't tell from the third such day. 7, 14 and 30 days stay. The UN Careers and BambooHR exploratory endpoints are not used.
3. **Schedule:** build now. Target the migration and the start of the report-only week by 4 January 2027 and switch-on about 13 January 2027. The 15 January checkpoint and keeping D-7 if switch-on slips stay.
4. **iCIMS:** keep the three sources unchanged and let the automatic retries run. The standing daily recovery approval is declined. From 6 January 2027 each execution run checks their DNS read-only; if iCIMS is back and a source is still paused, the control room proposes recovery. Validating an iCIMS check follows its return. This no longer blocks later work.
5. **Order:** the search order, lasting pause and city flip may be built during the report-only week, after the per-job build PRs have merged. Lane F onward is unchanged.

**Order**

1. Done on 31 December 2026: C-8 (#659 `cabbd4f1`), the Auto switch, the end-date removal (#662) and P-1 (#663)
2. Done on 31 December 2026: the contract amendment for the per-job rule and the search order (#665 `1d118a22`, docs only)
3. Done on 31 December 2026: the five stacked per-job build PRs #666 `23793a59`, #667 `3b74dccd`, #668 `d0a9bad6`, #669 `af7b8ad0` and #670 `144d0f23`. The promote applied `pjc_job_check.sql` after backup `aidjobs-aws-20261231-214356.dump`. `MODE` stays `report`; D-7 stays in force
4. The report-only week, from the promote of 31 December 2026 (31 December recorded as skipped `late`; first report run 1 January 2027 00:01 UTC). During that week the search order, the lasting pause and the city flip may be built; any not built then keep their place before lane F
5. Switch-on of the per-job rule, about 13 January 2027, with its own approval
6. Checkpoint on 15 January 2027. D-7 stays in force if switch-on slips
7. Lane F splits, with P-2 once C-8 has settled
8. DOC-4
9. Organisation and EIN creation, and T2-18 (country gap), before the employer wave
10. The employer wave
11. T2-19 (pay) and T8-06 (privacy), before beta

Outside the fixed order:

- **iCIMS** follows its return and blocks nothing. Read-only DNS check in each execution run from 6 January 2027.
- **Incremental pass and R-3 backfill:** one step triggered by catalogue size, before 10,000 jobs. The backfill keeps its own approval.

### Order of 30 December 2026 (kept as history)

This order replaced the earlier queue below. The job freshness decisions it carries out are in `job-freshness-decisions-2026-12-30.md`. The approval rules in section 3 still apply. C-7 merged that evening (#660 `72ca124c`).

1. C-8 (#659) and the Auto switch (decision 1; the write to Auto is prepared, not run, and needs its own approval)
2. The end-date removal (#662; decision 4)
3. P-1 (#663, the harness; its proposed follow-up for pass time is in `debt-register.md`)
4. The per-job rule (decision 2): the contract section 6 amendment (own approval), build, one week report-only, then switch-on. Target: live before 27 January 2027. Draft amendment and plan: `per-job-check-trial-2026-12-30.md`
5. The iCIMS fix (decision 5). The investigation found that no employer has moved and recommends keeping the three sources until iCIMS returns
6. The search order (decision 3), the lasting pause, the city flip and the R-3 backfill
7. Lane F splits, with P-2 once C-8 has settled
8. DOC-4
9. Organisation and EIN creation, and T2-18 (country gap), before the employer wave
10. The employer wave
11. T2-19 (pay) and T8-06 (privacy), before beta

### Earlier queue (26 December 2026, kept as history)

By the morning of 30 December 2026 every item above DOC-3 except C-7 and C-8 had merged. C-7 merged that evening and C-8 on 31 December. The actual merge order is in the ledger, `ledger-archive/closeout-2026-12-27-29.md` and `ledger-archive/closeout-2026-12-30.md`.

1. DOC-1
2. Q-2
3. Q-1
4. Q-3
5. Q-5
6. T-1
7. Q-4 (when INV-1 is done)
8. C-2
9. X-1
10. S-1
11. C-1 (production approval)
12. S-2 (production approval)
13. X-2
14. C-3 (production approval)
15. S-3
16. W1
17. C-4
18. S-4
19. X-3
20. S-6
21. C-5
22. DOC-2 (wave catch-up)
23. S-5 cutover (own approval, quiet time)
24. R-1
25. R-2
26. C-6
27. C-7
28. C-8
29. R-3 (production approval)
30. R-4
31. X-4
32. X-5
33. X-6
34. X-7
35. X-8
36. DOC-3
37. P-1, then P-2
38. Lane F splits
39. DOC-4
40. The employer wave

The weekly backup confirmation (Sunday 27 December after 10:15 IST, read-only) is checked alongside, and recorded in the next docs PR. (Confirmed 27 December 2026.)
