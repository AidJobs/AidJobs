# AidJobs — active debt register

**Purpose:** Operational front matter for open tech debt. Package design and full T-ID essays stay in `technical-debt-plan.md`. Agents and the owner open **this file** for the monthly calendar and P0/P1 queue.

**Last refreshed:** 27 December 2026 (DOC-2 wave catch-up: close-out Wave 1 and early Wave 2 merges #613–#624, W-1 #625, the first scheduled weekly backup confirmed, and the follow-ups collected during the waves). Repository tip when written: `bc9fa2a8` (PR #628 S-2; prior #627 C-3 `47f2b45d`, #626 C-1 promote `20b00c3d`, #629 X-2 `02a3237d`, #625 W-1 `79474b7a`, #624 S-1 `d4d09485`, #623 C-1 `2b5268eb`, #621 Q-6 `3ecf7658`, #622 X-1 `4ed966fe`, #620 C-2 `6f12e589`, #619 Q-4 `ecd75b5e`, #618 T-1 `5ede4dba`, #615 Q-3 `4fd22932`, #616 Q-1 `b987555c`, #617 Q-5 `4bd2d738`, #614 Q-2 `e0ea903f`, #613 DOC-1 `8f4a61ac`, #612 `2b3c5d91`). healthz `git_sha` is `bc9fa2a8` (#628, live 27 December 2026 19:26 IST). Amplify Git auto-deploy has now worked for sixteen merges in a row (#609–#624; #624 created `aidjobs-frontend` row `5ic473su8l`, Active); cause still unproved. `aidjobs-frontend-2` is a spare app (no domain) with deploy-on-push off since 26 December 2026; no merge since #611 has created an app2 row. **20 Dec obligation closed:** server temp copies deleted 20 December (owner-approved), and the first **scheduled** weekly backup succeeded on Sunday 27 December 2026 (see Dated obligations).

---

## Open P0 / P1 queue

Statuses: **Open** / **Building** / **Done**. Tip pointer: `current-state.md` + slim `progress-ledger.md` → **Now**. Full package text: `technical-debt-plan.md`.

| T-ID | Pri | Status | Note |
| --- | --- | --- | --- |
| T1-01 | P0 | Open | Deploy gate / rollback — **Deferred** (owner); do not start until named |
| T2-08 | P1 | Done | PR1 #596 `2424b7e7` (empty columns). PR2 persist + admin review — #600 `cd540fef`. Lightsail healthz `git_sha` `cd540fef` |
| T8-03 / T6-08 | P1 | Done | Deleted unused public AI search routes — #595 `7fc0ef46`. Live: parse/autocomplete **404**; facets kept |
| T6-05 follow-up | P0 ops | Done | ISR / Hobby write quota — #598 `b8144d98`: revalidate **21600** / sitemap **3600** + catalogue hook live. **12h/48h after-measure closed 26 December 2026** — replaced by the Amplify cache check (prerendered with `s-maxage=21600`, served from Amplify's stored copy, no CloudFront edge Hit). Catalogue revalidate hook **found and working** (361 of 362 calls answered 200); the "revalidate log after the next catalogue change" leftover is closed |
| T6-18 (part) | P1 | Done | Greenhouse detail re-fetch of saved jobs, Workday boards over 480 jobs (live boards have 78 and 16) and the 40-page own-site cap: **not a problem** (Step 1 measure, 26 December 2026). Throughput work continues under the close-out plan |
| Close-out DOC-2 | — | Building | Wave catch-up (this docs PR): backup confirmed, Amplify #613–#624, Wave 1 / early Wave 2 results, follow-ups. The afternoon merges of 27 December 2026 are added before hand-over |
| Close-out C-1 promote | P1 | Done | #626 `20b00c3d` (27 December 2026, 14:34:54 IST): `idx_jobs_source_id` built on the deploy; pre-merge check found no transaction older than 15 s; read-only verify: valid and ready, one index of that name, tracking row `applied` 09:05:13 UTC, `EXPLAIN` uses it. Also fixed the stale `UNAPPLIED` list in `scripts/_postprocess_schema_baseline.py` (now read from the manifest) |
| Close-out C-3 | P1 | Done (promote #634 open) | #627 `47f2b45d` (19:06:21 IST): one bulk read and one sightings write per source; search-text trigger narrowing **held**. Hard stops for the promote, read-only 13:40 UTC: production trigger as in the baseline; 0 of 5,859 jobs with out-of-date search text. The promote PR applies it under its own named approval |
| Close-out S-2 | P1 | Done (promote #633 open) | #628 `bc9fa2a8` (19:25:34 IST): held safety tables (`scheduler_lease`, `catalogue_signals`, `crawl_requests`), scheduler lease guard, Google state file lock. The tables are not created yet (live: one "no scheduler_lease table" line, scheduler started). The promote PR creates them under its own named approval (owner approved the apply in principle 27 December 2026) |
| Close-out X-2 / T3-04 part 1 / T8-11 | P2 | Done | #629 `02a3237d` (14:18:51 IST): Meilisearch dead path, part 1 (not `crawler_admin.py` or `main.py`). **T3-04 part 1 and T8-11 Done.** The rest of T3-04 goes in X-7 (follow-ups below) |
| Close-out X-3 | P2 | Open PR | #631 (open): old enrichment modules, scripts, test and frontend batch proxy deleted. Edits `ci.yml`, so rebase right before merge |
| Close-out W-1 | P1 | Done | #625 `79474b7a` (27 December 2026, 14:06:53 IST; frontend only, no backend deploy). Cache-key proof: the Amplify edge cache key on www includes the full query string (case-sensitive; repeated parameters distinct) and excludes cookies; `X-Amplify-Cache` (Hit/Miss) is the signal, CloudFront `X-Cache` always says Miss. Live results: see the ledger section "Merges 27 December 2026 (afternoon)" |
| Close-out S-1 (T6-15) | P1 | Done | #624 `d4d09485` (27 December 2026, 02:57 IST): connection reuse inside `db_connect` (budgets public 5, crawler 4, catalogue 2); fixed the latent double-encoded password delay found by T-1. Live: database logins about 150–200 an hour before, about 30–40 an hour after; hourly `[db_pool]` summaries 26 logins / 130 reuses, then 31 / 172, `wait_timeouts=0` |
| Close-out C-1 (held index) | P1 | Done | #623 `2b5268eb` (02:46 IST): held `idx_jobs_source_id` migration (not applied) and the page-plan query reads "description is blank" only. Live: the deploy listed the held file and `pending_active=[]`. Promote: #626 above |
| Close-out Q-6 | P1 | Done | #621 `3ecf7658` (02:35 IST): ISO closing dates (`YYYY-MM-DD`) read correctly; day-first patterns digit-bounded. Found by T-1's tests ("Closing date: 2027-01-31" was read as 27 January 2031). Live: no bad deadlines in the data (read-only check) |
| Close-out X-1 (T3-03) | P2 | Done | #622 `4ed966fe` (02:24 IST): six unused `core/` modules deleted (1,877 lines). Live: no `ImportError` after the deploy |
| Close-out C-2 | P1 | Done | #620 `6f12e589` (02:13 IST): `source_health.py` compares ids as uuid. Live: health scores identical before and after |
| Close-out INV-1 / Q-4 | P1 | Done | INV-1 cause: missing User-Agent — the server's mail request set none, so urllib's default `Python-urllib/x.y` went out and Resend refused it. Q-4 #619 `ecd75b5e` (02:02 IST) sends `User-Agent: AidJobs-crawl-health/1.0` and logs a safe error label. No server setting changed. Live: the daily crawl-health mail was sent with `http_status=200` at 05:30 IST on 27 December 2026; the 403 is fixed |
| Close-out T-1 | P1 | Done | #618 `5ede4dba` (27 December 2026, 00:19 IST): safety-net tests for `orchestrator.py` and `simple_crawler.py`; found the closing-date bug (fixed by Q-6) and the double-encoded password (fixed by S-1) |
| Close-out Q-3 | P1 | Done | #615 `4fd22932` (26 December 2026, 23:47 IST): no false updates from listing-only crawls; changed fields logged |
| Close-out Q-1 | P1 | Done | #616 `b987555c` (23:36 IST): website bucket gets the website limit (600 a minute); 429 log by bucket type; job-route limits and cache headers |
| Close-out Q-5 | P1 | Done | #617 `4bd2d738` (23:23 IST): warm restart (facts cache saved with a rules version key). Live: the startup facts pass went from 87 s to about 1 s |
| Close-out Q-2 | P1 | Done | #614 `e0ea903f` (23:11 IST): paused-source retry casts ids to `uuid[]` and re-pauses after one failure; also fixed the dated `test_search_indexing.py` time bomb that failed CI on `main` |
| Close-out DOC-1 | — | Done | #613 `8f4a61ac` (26 December 2026, 23:08 IST): close-out plan, Step 1 results, owner decisions, #612 |
| T6-04 | P1 | Done | Visitor vs edge rate limits (app-first) — #591 `2d2271e8`. Caddy untouched / not in that PR |
| T8-09 / T8-10 | P2 | Done | Feedparser bytes + apply_url http(s) allowlist — #590 `4fb270d9` |
| T2-09 | P1 | Done | Slice A: field / detection / score harness — #585 `0b5eba2c` (**no** public Remote UX). **Still queued (separate approve):** D-18 visible UI + production `work_modality` backfill/export |
| T1-03 | P0 | Done | Phase A: bootstrap + template — #586 `b5a76dbd`. Throwaway prove still gated (own approve before any resource) |
| T6-03 | P1 | Done | Landing catalogue warming 503 + Retry-After — #584 `d579f51a` |
| T2-06 | P1 | Done | Source empty / sharp drop / infra vs source / paused retry — #579 `ce8f0019`; migrate `t206_consecutive_empty` applied; pending_active=[] |
| T2-07 | P1 | Done | D-8 identity safeguards (count de-dupe, mail rate, add-source warn) — #578 `2a6a4c45` |
| T7-03 | P1 | Done | This register (sibling file + TD pointer) |
| T7-01 | P1 | Done | T7-01a stubs (#570); T7-01b archive + W-index (#574 `7dd0fbbf`) |
| T7-02 | P1 | Done | Decisions in official docs (#546) |
| T2-01 | P0 | Done | Open-job parity + `contracts/open_job.py` |
| T2-02 | P0 | Done | D-7 stale-job backstop (W-69 / W-72) |
| T2-03 | P1 | Done | Catalogue rebuild after daily expiry (#567) |
| T2-04 | P0 | Done | `us_state` path + apply |
| T2-05 | P0 | Done | Nonprofit / EIN / Gate 8 path + catalogue N/M |
| T1-02 | P0 | Done | Backup alerts + Phase B drill (hosted drill Done 17 Dec) |
| T1-04 | P0 | Done | Schema baseline |
| T1-05 | P1 | Done | Migration runner |
| T1-06 | P1 | Done | CI test-list guard |
| T1-07 / T1-08 | P1 | Done | Frontend typecheck / stub build / goldens (#568–#569) |
| T6-06 | P1 | Done | Sitemap feed + index (#571–#572) |
| T6-23 | P1 | Done | ISR caching close-out — #602 `f74130f5` |
| T6-26 | P1 | Done | Amplify Gen 3 host support and live www cutover — #604 `ea83b571`. D-12 replaced 24 December 2026; auto-deploy restored 26 Dec 2026 (#609) |

Other open P1/P2 rows remain in the TD plan tables; promote into this queue when they become Next.

---

## Tech-debt close-out plan (owner approved 26 December 2026)

Full text: `td-closeout-plan-2026-12-26.md` (do not duplicate here).

- **Step 1 results (section 1; read-only live measure, 26 December 2026):** keep the 2 GB server (two backend programs fit; about 1 GB spare today, about 500 MB at 25,000 jobs, estimate); revalidate hook found; T6-05 leftover closed; three live faults (mail 403, paused retry `uuid = text`, 429 bursts); waste that grows with volume (false updates, per-job row rewrites, whole-catalogue rebuilds, 95 s restart re-read, landing refresh about 50 times a day, repeated detail downloads, one database connection per query, scheduler scoring every loop); throughput about 600–900 sources fresh daily today, target 1,000+ sources and 25,000 jobs.
- **Owner decisions (section 2):** eleven, including two new ones — landing pages refresh only when their own jobs change (R-2), and public search answers may be cached at the edge for about 1 minute. Kept: the 8 recent ops scripts, the ten empty personal-data tables and `takedowns`. Admin controls that do nothing are removed, not relabelled. Workday budget change parked. Not now: parallel crawls, conditional requests, in-memory trimming.
- **Waves:** 0 record and investigate (DOC-1, INV-1); 1 quick fixes (Q-1 to Q-5, T-1); 2 crawl/website split (lane S) and crawler real-work-only (lane C); 3 change-only search refresh (lane R) and website edge caching (lane W); deletions (lane X); 4 prove it holds (P-1, P-2); 5 crawler file splits (lane F); then the employer wave. Merge queue: plan section 6, one at a time. Each production migration, the S-5 cutover, any server settings change and any data write need a separate named approval.
- **Progress (27 December 2026):** Wave 0 and Wave 1 are done (DOC-1, INV-1, Q-1 to Q-5, T-1), plus Q-6 (found by T-1). Wave 2 so far: C-2, X-1, S-1, C-1 (held index), W-1, X-2 (#629), C-1 promote (#626), C-3 (#627) and S-2 (#628) merged; open, none merged: X-3 #631, C-5 #632, S-2 promote #633, C-3 promote #634, S-6 #635, S-3 #636, C-4 #637. Status per item: the queue above; results: the ledger.

### Close-out follow-ups (collected during the waves; recorded by DOC-2, 27 December 2026)

Open items found while building or checking the close-out PRs. Each is small; none is started without being named. Lane and target step in the last column.

| Follow-up | Detail | Where it goes |
| --- | --- | --- |
| Overnight local-date test | `test_ux11_search_foundation.py::test_get_job_by_id_returns_none_for_deleted_or_expired` builds "yesterday" from the machine's local date, while `contracts/open_job.py` uses the UTC date. Between 00:00 and 05:30 IST a local run fails (seen in the X-1, C-1, C-3, S-2 and X-2 local runs); CI runs in UTC and passes. Still unfixed on `main` at `79474b7a` | Test-only fix: build the date from UTC (or pin the clock). Small lane T PR, own approval |
| Text id comparisons in `crawler_admin.py` | About 10 `::text = %s` id comparisons remain (analytics route's source, crawl history and statistics queries), found by C-2 (#620) | Lane S (after S-5) or X-7 |
| X-7 remaining Meilisearch list (from #629) | `app/crawler_admin.py` (27 mentions); `main.py` (15: `/api/search/status`, `/api/admin/search/status`, `/api/admin/search/settings`, `/api/admin/search/init`, `/api/admin/search/reindex`, `/api/admin/setup/status`, setting reads); the `SearchService` stubs #629 keeps for those routes (`meili_enabled`, `meili_client`, `get_search_status`, `get_search_settings`, `reindex_jobs`, `_init_meilisearch`); `app/config.py` `is_search_enabled` and `AIDJOBS_ENABLE_SEARCH` (go with `/api/capabilities`); the `meilisearch` package in `requirements.in`, `requirements.txt` and `requirements-test.txt` (still imported by `crawler_admin.py` and `tests/test_admin_crawler_errors.py`; removing it earlier would turn the crawler-admin `/sync` 400 into a 500); the frontend public proxy `app/api/search/status/route.ts` and its `publicProxies.test.ts` entry. Review nits left for X-7: a test faking a now-unreachable init failure, three imports already unused on `main`, the setup page type dropping `meili`, the "search projection skipped" warning no longer logged. Kept elsewhere: the `orchestrator.py` docstring (lane S), `infra/lightsail/env.template` and `testdata/throwaway.env.example` (host settings step), `scripts/delete_invalid_jobs.py` (X-6) | X-7 (after S-5) |
| Meilisearch settings on the server | Remove `MEILISEARCH_URL`, `MEILISEARCH_KEY`, `MEILI_HOST`, `MEILI_API_KEY`, `MEILI_MASTER_KEY`, `MEILI_JOBS_INDEX` if present (read by nothing after X-2 / X-7) | Host settings step with its own approval, together with `EXTRACTION_USE_STORAGE`, `EXTRACTION_SMOKE_LIMIT`, `INTERNAL_API_KEY` (plan, lane X) |
| X-1 doc nits | Docs still name deleted `core/` modules: `security-hardening-plan.md` (2 mentions, `pre_upsert_validator`), `growth-and-seo-plan.md` (1, `domain_limits`). Archive files stay as history | A later docs sweep (DOC-3) |
| C-3 concurrency trade-off (#627) | Accepted on purpose: the bulk read is a READ COMMITTED snapshot, so a plainly unchanged job is row-locked only at the sightings write at the end of the save. An admin edit or soft delete during the save is not lost (a soft delete stays deleted); the job may be counted `seen` rather than `seen_again` on that run. `FOR SHARE` was rejected (it would lock the whole source for the save) | Record only; recheck in P-2 |
| C-3 trigger promote PR | Must update `test_held_c3_trigger_fires_only_for_the_search_columns_and_rolls_back` in `test_crawl_ownership.py` (CI's `migrate apply` will have narrowed the trigger first: start from the narrowed definition and restore it in the `finally` block) and the `test_migrate_runner.py` expectations. Before merging it: the two read-only hard stops (trigger definition matches the baseline; `search_tsv` mismatch count is 0, else a backfill with its own approval) | C-3 promote PR, own production approval |
| S-2 promote PR | One PR, never two: `git mv` the held file and list it last in `[active]`; `infra/roles/02_grants.sql` adds the three tables (`aidjobs_app` select/insert/update/delete, `aidjobs_readonly` select); `tests/sql/role_stub_tables.sql` adds them; the `ci.yml` role step table count goes from **41 to 44**; `tests/test_db_roles.py` moves them from `HELD_TABLES` to `PRODUCTION_TABLES`; `held/README.md` and the baseline header. Apply with the master database user (not `aidjobs_migrate`), at a quiet time, then restart and check the `crawl_scheduler` lease row renews. Never re-run `02_grants.sql` after the tables exist but before this PR merges (it would strip the lease grants and stop crawling). **After the S-2 apply, the weekly drift check will report three new tables** (`scheduler_lease`, `catalogue_signals`, `crawl_requests`) until the baseline is refreshed; that report is expected | S-2 promote PR, own production approval; baseline refresh after it |
| Stale Gate 8, baseline-header and manifest comments | At `79474b7a`: the `infra/schema_baseline.sql` header says `gate8_organisation_foreign_keys.sql` "is [active] (FK promote; apply on Lightsail deploy …)", although it was applied on 17 December 2026; the `infra/migrations/manifest.txt` header says `[active]` is "empty until a numbered file is approved", although it lists five files; `scripts/_postprocess_schema_baseline.py` still names both Gate 8 files as `UNAPPLIED` ("left for T1-05 / Gate 8"). #626 `20b00c3d` fixed the script (reads `UNAPPLIED` from the manifest's `[held]` section) | Comment-only tidy in the next promote PR (C-1 / C-3 / S-2) |
| `migrate.py` has no apply lock (from #626) | Two `migrate.py apply` runs at once are not prevented. Deploys are serialised by the workflow's `concurrency: group: deploy-lightsail` (`cancel-in-progress: false`). **Do not hand-run `migrate.py apply` on the server while a deploy runs.** An advisory lock in `migrate.py` would close it | Record now; optional small PR later, own approval |
| Google state file limits (from #628) | The directory is not fsynced after `os.replace` (a power loss can bring back the previous state file); once two processes send, both can send the same URL before either records it (costs quota, loses nothing) | S-3 gives sending to one process; S-6 |
| C-3 rebase review nits (#627) | `test_migrate_runner.py` checks the hand-written baseline header wording `Unapplied (held; C-3`, which the next baseline refresh will change; the C3 constants are used above their definition; the C-3 refuse test has no `conn.rows == {}` check and needs its decoy rewritten when C-3 moves to `[active]` | C-3 promote PR |
| gh CLI account switching (execution PC) | On 27 December 2026 the gh CLI's active account switched to a non-owner account between merges (one merge refused with a permissions error, then retried as AidJobs). Cause not found. The merge helper now runs `gh auth switch --user AidJobs` and checks `gh api user` before every merge | Keep the check; owner may remove the other account from the PC |
| Promote file headers still say HELD (#633, #634) | `s2_safety_tables.sql` and `c3_jobs_tsv_trigger_columns.sql` were moved to `[active]` byte-identical, so their header comments still say "HELD" and that the deploy does not run them; the S-2 orchestrator no-table log line also names the held migration. Runbooks `schema-migrations.md` (lines 11 and 39) and `schema-baseline.md` not yet updated for the promotes | Comment and runbook tidy in the next docs catch-up after both promotes merge |
| One website process only (from #636) | S-3 signals reach one consumer and the caches live in that process's memory, so exactly one website process may run. S-4/S-5 notes from #636: stale `running` crawl requests after a crawler crash, enrich quiet-hour checks, the same crawl concurrency setting in both units, pruning leftover signals when switching back to role `all` | S-4 / S-5 (S-5 must not add uvicorn workers) |
| Google update priority (from #635) | Deletes are still sent before updates, so up to 600 queued deletes can delay new jobs' update notices by up to three days (better than the unlimited backlog before) | Own small item if Google quota warnings continue |
| C-5 follow-ups (from #632) | Admin crawl review panel shows only new rejects per run (relabel: lane S); RSS and API crawls still write one reject row each (`admission.py`, two lines) | Small follow-ups, own approval |
| C-4 rotation cost (from #637) | Up to 2 saved jobs per Oracle/Cornerstone crawl are re-read for freshness (`API_ROTATION_CAP`); with a 10 s delay a no-new-jobs crawl takes about 20–30 s, not seconds. Oracle boards over 80 jobs and Cornerstone over 40 can now complete, so absence expiry starts there for the first time | Watch in the C-4 live check |
| NRDC `robots.txt unreachable` warning | Seen in the #627 log read (27 December 2026) and twice since 20 December; existing behaviour, not caused by C-3 | Record only; look at it in lane C if it recurs |
| Job-panel rate key (from #616) | Browser `/api/jobs/*` calls go through the plain rewrite, so they are keyed per Amplify address, not per visitor | Route them through an edge-key Route Handler like `/api/search/*`; lane W, later |
| Oxfam GB WAF refusal | Oxfam GB's site firewall still refuses the crawler (seen in the overnight 26/27 December logs). Known (W-39) | No change without its own approval (W-39) |
| WRI Workday `robots.txt` refusal | WRI's Workday board refuses the crawler through `robots.txt`; the crawler obeys it, so the source yields nothing | Source decision (pause, or another listing) with its own approval |
| Eleven 422 answers, overnight 26/27 December | Eleven HTTP 422 answers were seen overnight; not yet attributed (route, caller and cause unknown) | Read-only look in the next live check (P-2 or the next DOC catch-up) |

---

## Accepted risks (with expiry)

| Risk | Acceptance | Expiry / next review | Action if expired |
| --- | --- | --- | --- |
| Dev-tool Dependabot advisories (`deepmerge`, `glob`, `minimatch` / related dismissals) | Accepted for development-only tools; monthly check via Dependency audit | **1 Feb 2027** renew or end | Reopen alerts; propose bump plan |
| Amplify Pro usage (USD 20 a month, overage off) | Production frontend on Amplify Gen 3 (D-12, 24 December 2026). Watch CDN and compute on the monthly review | Monthly | If usage approaches a Pro limit, report to the owner before any plan change |
| Unused Vercel project kept as fallback | Owner decision later; Git disconnected | Until the owner decides | Remove only with a separate approval |
| Four tables excluded from weekly DB backup | Explicit T1-02 decision | Review with restore runbook / next backup audit | Revisit exclusion list |
| T1-01 deploy hardening deferred | Owner deferral | Until control room names T1-01 | Build only when approved |

---

## Dated obligations

| Date | Item | Window | Next review |
| --- | --- | --- | --- |
| **20 Dec 2026** | Delete server temp backup copies | **Done 20 Dec 2026** (~22:55 IST, owner approve phrase "Approve delete 20 Dec server temp backup copies (keep …)"). Deleted and verified gone: `~/aidjobs-pre-cutover-20261213T095247Z.dump`; `~/env-backup-before-{aws-20261213T095247Z, rename-20261213T131918Z, tls-20261213T144051Z, tidy-20261213T183915Z, migrate-url-20261216T153642Z, migrate-url-direct-20261216T163621Z}`; `~/aws-db-copy-aidjobs.log`; `~/aws-cutover-20261213T095247Z.log`; `/tmp/aidjobs-cat-rebuild.log`; `/tmp/aidjobs-cat-rebuild2.log`. Local copies (weekly dumps, `db-backups\aidjobs-pre-cutover-20261213T095247Z.dump` 7,304,370 bytes) kept. Read-only re-inventory 26 Dec 2026: only `~/env-backup-before-pgbouncer-20261213T160752Z` (3,290 bytes, mode 600; **kept on purpose** — `infra/pgbouncer/rollback-pgbouncer.sh` restores the oldest `env-backup-before-pgbouncer-*`) and `/tmp/hz.json` (92 bytes, a 16 Dec healthz response) remain; `df -h /` 5.9 G of 58 G used (11%) | Any further host delete needs its own approve naming exact paths |
| **20 Dec 2026** | Confirm first weekly backup | **Done 27 Dec 2026 — first scheduled run confirmed** (control room, read-only). Task "AidJobs weekly AWS database backup" last result **0** for the Sunday 10:00 IST run; new dump `aidjobs-aws-20261227-100001.dump` (10,052,661 bytes; contains `jobs` and `sources`); S3 upload to `aidjobs-db-backups` at 10:01:53 IST; daily age check OK. History: 26 Dec 2026 read-only inventory: local `aidjobs-aws-20261220-214319.dump` (8,771,261 bytes; `pg_restore --list` has `TABLE DATA public jobs` and `public sources`, 317 listed entries / header 322) and matching S3 object `aidjobs-db-backups/aidjobs-aws-20261220-214319.dump` (same size, 2026-12-20T16:14:15Z). But task "AidJobs weekly AWS database backup" last result **1**: the scheduled run at 12:31 IST failed (`FAIL local port 15432 is already in use`; alert emailed); the good dump came from a manual rerun at 21:43 IST. Daily age check: last result 0, `CHECK OK` every day 21–26 Dec | Closed. Monthly checklist item 3 (backup age) continues; keep port 15432 free and the PC on and signed in around Sunday 10:00 IST (the task does not wake the PC) |
| ~10 Jan 2027 | Propose deleting paused Supabase (needs separate approval) | Reminder | Reminder only — do not delete without approve |
| January 2027 | First AWS invoice check | Reminder | First working session of January |
| 1 Feb 2027 | Renew or end accepted dev-tool advisories | Accepted-risk expiry | Monthly checklist + Dependency audit |
| Later | Remove the unused Vercel project (D-12 fallback) | Owner decision later | Do not remove without a separate approval |
| Later | IAM permissions for the CLI profile: give IAM user `aidjobs-amplify-preview` the Amplify Gen 3 permissions it needs so CLI work does not use the root user (root session signed out 26 Dec 2026) | Parked until the owner names it | Recommendation only |
| 2 Oct 2027 | AWS credits slice (~$116.53) + Python 3.11 EOL window | Far calendar | Mid-2027 planning |
| 17 Jan 2028 | Paused Supabase no longer resumable | Far calendar | Before this date if keeping data |
| 31 Oct 2028 | Activate $1,000 credit expires | Far calendar | Track in AWS console |

Past calendar rows that are Done (e.g. 15 Dec live 404 check) stay in the TD plan Part 7 table; not repeated here.

---

## Monthly review checklist

First working session of each month (owner + agent):

1. **Dependabot / accepted risks** — latest weekly Dependency audit + dismissed alerts; record date; reopen if a trigger fires (through 1 Feb 2027).
2. **AWS invoice / credits** — spend vs Activate balance; note unusual lines.
3. **Backup age** — weekly off-server dump present and not stale; S3 / local second copy as configured in T1-02.
4. **Amplify usage** — Pro limits vs traffic (D-12). Note the unused Vercel project only as the kept fallback.
5. **Dated obligations** — any row in the table above that is past-due or due this month.
6. **Open P0/P1 queue** — update Status column; point Next at control-room Now tip.
7. **Snapshots** — D-11 automatic snapshots still on for `aidjobs-backend` (keep 7).

Ledger **Now** tip should only say “calendar → `debt-register.md`” rather than repeating these rows.
