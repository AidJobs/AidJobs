# Supabase egress over quota — investigation and plan (W-57)

> **Superseded, 13 December 2026: the problem is solved by leaving Supabase.** The production database moved to AWS Lightsail PostgreSQL 17.12 (private, same region as the backend) at about 15:25 IST on 13 December 2026, before the 15 December restriction date; the site no longer reads Supabase, so its egress quota no longer matters. Plan, review and cutover record: `supabase-to-aws-migration-plan.md` (sections 3A, 3B, 3C); ledger W-57. Supabase is **kept aside, not deleted and not relied on** (the user's decision, 13 December 2026); as checked on 13 December 2026 (signed in, read-only) the project is still running (its settings page offers "Pause project"), the banner still says restrictions begin 15 December 2026, and deleting or pausing it is the user's call. The reductions in this document (P0, P2 and the rest) stay in the code and still help the new database's load; the sections below are the history.

**Status:** Investigation done 12 December 2026 (read-only, Verified where marked). **Plan approved by the user on 12 December 2026** (P0, the plan, and a 5-minute delay for new jobs reaching search); the build was merged as `f2358efa` (PR #503) and is live. P0 results, the build and the live findings are recorded in the ledger (W-57). P2 (approved by the user on 12 December 2026): the frontend sitemap reads the in-memory discovery path instead of the database (about 43 MB a day), falling back to the database path once if the index is warming; built on `fix/sitemap-discovery-path`. No database write, crawl, or reindex; no Supabase setting was changed.

**P0 findings that change section 2:** the search-index retry-per-request hypothesis (item 3) is **not** supported on Lightsail (no failures logged; equal pass counts). The main cause is confirmed: about 84 passes in 16 hours, each re-reading about 13.5 MB of descriptions plus the catalogue, including passes after crawls that changed nothing. The retry back-off stays as a small safeguard.

**Search-style queries, traced 12 December 2026 (code and one read-only `SELECT`):** variant 1 is the public database search (`_search_database_sync`); variants 2 and 3 are the Meilisearch projection and reindex (they do nothing unless Meilisearch is enabled). An open job's search row averages **323 bytes** (max 782), so the 2.74 M rows are about **0.9 GB** over the window, about 7% of the total. Which callers send them, and whether Meilisearch is enabled on the host, are not read yet. **P1 item 4** (one startup pass) was built after the first review: it saves only about 1.5 MB a restart, because the first full facts read stays; keeping facts on disk across restarts is recorded as a later option.

## 1. What Supabase shows (Verified, 12 December 2026, dashboard, signed in)

- Organisation "AidJobs", **Free plan**, one project, billing cycle **19 Nov to 19 Dec 2026**.
- Banner: "Organization exceeded its quota in the previous billing cycle (Egress Exceeded)". **Grace period until 9 January 2027.** After that the Fair Use Policy applies if usage stays over quota; Supabase says requests to the project then return **HTTP 402**. For AidJobs that would stop the backend reading the database.
- Only **egress** is over quota: **12.93 GB of 5 GB (259%)**, overage 7.93 GB. Everything else is far under: database 51 MB of 500 MB, log ingestion 0.27 of 1 GB, cached egress, storage, users, realtime and edge functions all 0.
- Egress per day: near zero until about 27 November; 3 to 5 December rising; **about 1.5 to 1.7 GB a day on 9 to 11 December**; about 1 GB so far on 12 December. At that rate the next cycle's 5 GB is gone in about 3 days. **The target is at most about 160 MB a day (5 GB over 30 days); aim for under 100 MB.**
- Project: Southeast Asia (Singapore) `ap-southeast-1`, **Nano** compute (0.5 GB shared), 60 connections. The backend host (Lightsail) is also in Singapore, so the traffic is region-local but still counts as Supabase egress.

## 2. Cause (code and Supabase Query Performance; sizes are an estimate)

The database is small. The egress is the backend **re-reading the whole open catalogue again and again**. From `pg_stat_statements` (one read-only `SELECT`, 12 December 2026; the stats-reset date was not read):

| Query | Calls | Rows returned | Where in the code |
| --- | --- | --- | --- |
| Open-job catalogue **without** description (`j.id, j.title, j.org_name, ... s.org_type`) | **3,361** | **5.78 million** (about 1,720 per call) | `landings.load_open_landing_jobs()`, called from `catalogue_rebuild`, from `public_search_index.rebuild_sync()` and from the landings cache |
| Open-job catalogue **with full description** (`description AS description_for_facts`) | **757** | **1.34 million** (about 1,770 per call) | `title_facts_cache._load_open_job_facts()`, first step of every `catalogue_rebuild` pass |
| Search-style row queries (`id, org_name, title, location_raw, ... level_norm ...`), three variants | 18,317 / 5,700 / 4,931 | 1.76 M / 0.56 M / 0.42 M (about 96 rows per call) | to be traced in P0 (not read in this investigation) |
| `pgbouncer.get_auth`, and type-lookup queries | 115,669 and 3,895 | tiny | a new database connection on almost every call (`psycopg2.connect` per call); little egress, but wasteful |

The full-description read is the heaviest per call (a job description runs to several KB; `SECTOR_DESCRIPTION_LIMIT` is 8,000 characters), so about 757 such calls is plausibly several GB by itself. **Not verified:** the exact byte split; the average description size (a second query was blocked, and nothing was asked of the user).

Why it repeats (Verified in code):

1. `orchestrator.finish_run` calls `schedule_catalogue_rebuild(True)` after **every** successful crawl finish, even when the crawl changed nothing. The coalescing from 10 December (`free-tier-memory-efficiency-plan.md`, 2.5-second debounce) merges bursts but still runs a full pass per quiet gap, and it reads everything.
2. Each pass re-downloads every open job's full description (title-facts), then loads the catalogue again for landings and the index. Nothing is incremental.
3. `public_search_index.get_live_index()` starts a **new full load whenever the index is not built and no rebuild is running**. If a load fails (for example the 15-second statement timeout on the Nano database), there is no back-off, so the next request starts another. The 3,361 against 757 calls suggests loads outside the coalesced pass. **This is a hypothesis; P0 checks it in the logs.**
4. Startup runs three separate caches; restarts and deploys (many on 11 and 12 December: Lightsail move, HTTPS, swap, reboot) each repeat that.
5. More sources and crawls since late November (onboarding and discovery waves) mean more finishes, so more passes. Egress per pass also grows with the number of open jobs, so it gets worse at launch scale.

## 3. Plan (solution 1: stop re-downloading the catalogue). Not approved.

**Goal:** daily egress at most about 100 MB on a normal day, with identical public behaviour (same search results, facets, landings, facts). No schema change, no database write, no new dependency.

**P0. Measure (read-only, before any code).**
- Count rebuild log lines on the host per day (`[title_facts] cache rebuilt`, `[public_search_index] cache rebuilt`, `cache rebuild failed`, `catalogue_rebuild`) and the startup count, to confirm or reject hypothesis 3 and to see how many passes crawls cause. Needs the user to run `journalctl` on the Lightsail host (or approve SSH use by the agent).
- Trace the three search-style row queries (callers and whether they select description).
- Measure the average and total open description size with one read-only `SELECT` (needs the user's approval for that query).
- Verify, in `contracts/upsert.py` and the writers, which fields change when a crawl "updates" a job, so the no-op rule below is exact.

**P1. Build (one pull request, backend only).**
1. **Skip no-op rebuilds.** After a crawl finish, schedule the pass only if the finish created, updated, expired, returned or restored at least one job (from the finish `result`), not on every finish.
2. **Throttle full passes.** Add a minimum gap (proposed 5 minutes, trailing edge, so the last change is always picked up) on top of the 2.5-second debounce. Cost: a new job can take up to about 5 minutes to appear in search, which the user must accept.
3. **Incremental title-facts.** Replace "read every description" with: one cheap query returning, per open job, its id and a server-side digest of the fields the facts depend on (`md5` of title, description, deadline-presence, contract type, remote, language, source); then read full rows **only for ids whose digest changed or that are new**; drop ids no longer open. Keep the previous facts for unchanged jobs. This does not rely on `updated_at` being bumped. The pass result must equal a full rebuild (a test compares the two on the same rows).
4. **One catalogue load per pass, everywhere.** `rebuild_sync()` in the search index and the landings cache reuse the pass's single load or the cached list instead of loading again; startup runs one pass, not three.
5. **Back-off on failure.** `get_live_index()` must not start a new full load on each request after a failed one: at most one attempt per minute (or exponential), serving the degraded answer meanwhile.
6. **Counters.** Log the rows and bytes each pass reads and why it ran (finish, startup, retry), so the next review can see it.

**Out of scope (recorded, separate):** pooling the database connections (115k `get_auth` calls; little egress), moving facts into a stored column (a schema change and contract decision), any change to search matching, and any move off Supabase (section 5).

**Tests.** Digest-incremental facts equal a full rebuild (including a changed description, a removed job, a new job, a restored job); no-op finish schedules nothing; a burst of finishes causes one pass; throttle lets the last change through; a failed load is not retried per request; counters present; full backend suite green.

**Review.** Independent read-only review of the pull request, with its fixes taken, before the merge request.

**Live check and acceptance (after merge and Lightsail Live, `git_sha` on `/api/healthz` matches).**
- Supabase usage: the **Egress per day** chart for the first full day after deploy at or under about 150 MB (target 100 MB); refresh is hourly. Query Performance: the full-description query's call count grows by at most a few per hour.
- Public answers unchanged: the same read-only search, facet and landing calls as before the change return the same numbers (the method used for PR #498).
- If the first full day is over 150 MB: stop, read the new counters, and report before changing more.

**Watch:** the new cycle starts 19 December. At today's rate a deployed fix is needed within days of that; the hard deadline is **9 January 2027**. Reasonable timeline: approve now, build and review, merge by about 16 to 18 December, so the first full cycle day is mostly clean.

## 4. Approvals asked (the user's decisions)

1. Approve **P0 (measurement)** now: host log counts and one read-only description-size `SELECT`. Recommended: yes.
2. Approve the **plan above** (covers the build, the review and its fixes). Recommended: yes.
3. Accept a **5-minute** worst-case delay for new jobs to reach search (or choose a different gap). Recommended: 5 minutes.
4. The merge is a later, separate approval naming the head commit.

## 5. Option: run the database on AWS instead (not proposed now)

Asked by the user on 12 December 2026. Summary of the agent's answer:

- **Update 13 December 2026:** the AWS credit's covered list was read and **does include Lightsail and RDS** (so the "unconfirmed" below is now confirmed); prices, runway and the open checks are in `aws-credits-and-services.md`. The dashboard banner now gives **15 December 2026** as the date restrictions begin, not 9 January 2027.
- **Possible.** Supabase's egress cap is Supabase's; a PostgreSQL on AWS Singapore (Lightsail managed database, or RDS) next to the backend has no egress cap, and same-region private traffic between the instance and the database is not charged. The three extensions in `infra/supabase.sql` (`uuid-ossp`, `pgcrypto`, `pg_trgm`) exist on AWS PostgreSQL.
- **It is not the fix.** The backend would still re-read the catalogue constantly; that wastes time, CPU and (on other hosts) money, and it grows with the number of jobs. P1 is needed either way.
- **Cost and work (to confirm on AWS's pricing pages):** the smallest Lightsail managed PostgreSQL is about US$15 a month (1 GB memory); RDS is similar or more. Supabase Pro is about US$25 a month (250 GB egress, daily backups). The user holds AWS credits (about US$1,137 per the employer-side plan, 7 November 2026), but whether they cover a database is unconfirmed. A move needs: a PostgreSQL 17 target (the server is 17; backups need `pg_dump` 17 or later), a dump and restore of the public tables, recreating the `aidjobs_app` and `aidjobs_readonly` roles and grants (security stage 6), a new connection string in the host `.env` (never printed), a short freeze window, a rehearsal, and a way for the local read-only backup to reach a private database. It touches the production database and the migration contract, so it needs its own plan, independent review, and a recorded contract decision.
- **Loses:** the Supabase dashboard (query performance report, usage), the pooler, and the security work already done around the closed Data API and RLS (not needed if the database is private, but the model changes).
- **Recommendation:** do P1 first. Then compare **Supabase Pro** against an **AWS database** before launch, on cost, backups, and the work. Agent's lean: stay on Supabase (Pro when backups or headroom are wanted), because it keeps the verified security setup and avoids a production migration just before launch; revisit AWS if credits cover it and the user prefers one provider. This is the user's decision, not recorded as made.
