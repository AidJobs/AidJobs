# AidJobs technical-debt plan (TD-00, ledger W-58)

**Operational register (start here for open debt / calendar):** docs/architecture/debt-register.md (T7-03). This file remains the authoritative package text.

Status: **approved and in execution** (owner approved the plan 15 December 2026; packages are shipping under ledger W-58 onward). As of live tip `4dcaa591` (PR #561 readonly GRANT; #560 Gate 8 organisations DDL, 17 December 2026): merged path includes T8-01 (W-60), T1-06 (W-61), T2-01 (W-63 + PR #551), T1-02 (W-64; **Phase B Done** 17 Dec), T6-05+T6-02 (W-65), T6-11 Google-quota (W-66), T1-04 (W-67), T6-01+T6-07 (W-68), T2-02 / D-7 (W-69 / W-72), schema baseline + absorb w69 (#550), T1-05 (W-70), T8-02 (W-71), T2-20 (W-73), T7-02 docs (#546), T2-04 PR1–PR3 (#552–#555) with production `us_state` apply (653), T2-05 Slice A (#558) + **Gate 8 organisations applied** (#560; 142 rows; organisation_id filled; FK held) + #561 GRANT file; **Slice C EIN dry-run Done (PR #562; apply held)**. **T3-04:** Meilisearch removed (docs; code deletion later). **D-11:** automatic snapshots on for `aidjobs-backend` (keep 7). **Orchestration (D-17):** one control-room chat + one execution chat (multiple agents allowed inside that chat only). **Still open:** `aidjobs_readonly` GRANT on `organisations` (02_grants re-apply, named); T2-05 EIN backfill / cohort merge; Gate 8 FK. Each remaining package still needs its own approval to investigate, to plan and to merge, as AGENTS.md and the ledger require.
Basis: code at commit `f8c68acc` (the investigation); read-only measurements of the live site, the AWS host and the production database on 12 to 15 December 2026; thirteen independent read-only audits (Part 9). One urgent fix found on the way is already merged (W-59, PR #524, `fff2a027`, 14 December 2026).
Scope: **engineering only.** SEO strategy for the US market, visual design and the brand name are not technical debt and are not in this plan (Part 6 says where they go). Plain defects that happen to touch search engines, such as the sitemap losing jobs, are engineering bugs and are in.

How findings are marked: **V** = I checked it myself in the code or live; **A** = an audit read it from the code and I have not re-run it; **U** = unknown, needs the host, the database or a console (Part 7 lists the checks). Priorities: **P0** fix before promoting the beta; **P1** during stabilisation; **P2** selective; **P3** defer.

---

# PART 1. FOR THE OWNER (no technical knowledge needed)

## 1.1 Verdict

AidJobs works and its core rules are well designed. The part that decides what a job is and how it is saved (one writer, one crawl scheduler, strict checks on every web fetch, a locked-down admin) is the strongest part of the system and the plan protects it.

The debt is around that core, and it matters now because the plan is to grow from about 2,300 jobs to 3,000, then 10,000, then 25,000. In plain terms:

1. **We can't undo a bad update, and can't prove we can rebuild.** Updates go live on merge, are not blocked by failing tests, and have no "go back". The weekly backup depends on one PC and has never been restored on AWS. The server can't be rebuilt from the repository. The database structure in the repository is "an older approximation" of production.
2. **One program does everything.** The same Python process serves visitors, crawls employers, rebuilds the search index and sends the daily mail, on one 2 GB server. Each deploy takes the site down for roughly 20–70 seconds (an estimate; not measured), and several slow calls can freeze everyone.
3. **When something goes wrong, the system gives an answer that looks fine.** A busy database becomes "job not found" (and a cached 404). A failed landing-page load becomes a cached "unavailable" page. A search failure becomes "OK, zero results". Nobody gets an alert for a failed backup, a stopped crawler, a full disk or an empty sitemap.
4. **The same rule is written many times.** "Is this job open?" has about seven separate definitions and about 15 copies in queries; they can disagree. The same is true for job identity, dates, places and ATS detection. Nothing proves the backend and the website agree on what a job looks like.
5. **The US numbers rest on weak data.** State is not stored (it is guessed from the end of the location text at display time). "Nonprofit" is a label plus a name pattern with no tax-record check. State and nonprofit data are still weak (T2-04, T2-05 / Gate 8). The D-7 stale-job backstop is live in code and production (W-69 + W-72); shelf behaviour will mature as history accrues — 14 December counts in the tables are pre-D-7-DDL.
6. **There is a lot of code nobody uses.** About 6,600 lines of backend code, 13 broken scripts, 48 old notes and unused frontend files sit next to live code and look the same.
7. **One live markup defect was fixed; T8-01 is closed.** T8-01 (structured-data breakout) is merged and live (W-60); live count was 0. Hybrid/unclear jobs marked to Google as fully remote is fixed since 14 December 2026 (W-59, PR #524). Remaining markup work is T2-09 / D-18, not T8-01.
8. **The documents are still too big.** T7-02 merged (PR #546, 16 December 2026) records D-1..D-9 in official docs; ledger split (T7-01) and the active register (T7-03) are still open.

## 1.2 Root causes (why there are so many symptoms)

The audits' ~200 individual findings reduce to ten structural causes. The plan fixes causes, not a list of symptoms.

| # | Root cause | Plain words |
|---|---|---|
| RC-1 | Rules were added around old code, and the old code was never removed | Four generations of crawler, search and enrichment code still sit in the tree. |
| RC-2 | No single owner for each business rule | "Open job", identity, dates, places, ATS hosts are each written several times. |
| RC-3 | One process, one server, one worker | Everything shares one CPU, one memory pool, one set of 14 database connections. |
| RC-4 | Failures are turned into plausible answers | "Could not ask" is reported as "not found", "ok", or a normal page. |
| RC-5 | No enforced contract at the edges | Backend answers, website types, database structure and settings have no checked definition. |
| RC-6 | Releases are unguarded in-place edits | No rollback; no deploy test gate; migration runner merged (W-70) with first tracked production apply (W-72) — remaining release guards are T1-01 / CI (T1-07). |
| RC-7 | Recovery and detection depend on people and one PC | Backup, alerts and runbooks are thin or manual. |
| RC-8 | Time and resource budgets don't line up | Inner waits outlast outer ones; no cap on connections, memory, disk or database transfer. |
| RC-9 | Names describe history, not role | `app`, `core`, `contracts`, `crawler_v2`, `pipeline`, `render_build.sh`, `packages/`. |
| RC-10 | The US strategy and the data model don't match | State, nonprofit status and "open" are not stored in a form the strategy can count. |

## 1.3 What to do first, and why

**Recommendation: start with TD-01 (reproducibility and regression protection), together with the small, tested fixes in the public site (chat 2) and the data checks that only add tests (chat 3). Do not start the code-moving cleanup (TD-03 to TD-05), any production database write, or any new database column until TD-01's safety net exists (section 4.2 has the exact gates).**

Reasons, in plain words:
- Every other package changes the code. A change is only safe if you can test it, release it carefully and undo it.
- It also answers your own point: recover AidJobs without relying on one database, one PC, or one server.
- The security fix is tiny and independent. It should not wait.

Order and why (full detail in Part 4):

| Step | What | Why here |
|---|---|---|
| 0 | You approve this plan (the decisions in section 1.4 are already taken) | The strategy is written down before it drives data work. |
| 1 | **T8-01 urgent fix**: safe structured data on job and landing pages, as its own small PR | A live hole. Small, isolated, can be tested. |
| 2 | **TD-01** safety net: tests, schema baseline, rollback, backup restore, server rebuild, alerts | Brakes before speed. |
| 3 | **TD-06 "stop the silent failures"** (the P0 and quick P1 items): job and landing pages must not turn an outage into a cached 404 or error page; fix the shared rate limiter; sitemap beyond 5,000; cold-start freeze | These are launch risks, small, and independent of the big work. |
| 4 | **TD-02** data integrity: the "open job" rule, stale jobs, state, nonprofit verification | Defines what "3,000 US nonprofit jobs" means. |
| 5 | **TD-08** the rest of security and **TD-07** documents, in parallel with step 4 as docs-only | Cheap and independent. |
| 6 | **TD-03 → TD-04 → TD-05**: verified removal, then consolidation, then splitting big files | Safe only once TD-01 tests exist. |
| 7 | **TD-06 capacity and resource guardrails** at 3,000, 10,000 and 25,000 synthetic jobs | Proves headroom before marketing. |

Step 3 now includes the confirmed caching fix: the pages that should be cached are not (T6-05), and fixing that without fixing T6-02 would cache error pages, so the two ship together. Steps 1 to 5 can run as **three parallel work chats** with separate code areas (section 4.2), decided by the owner on 14 December 2026.

## 1.4 Decisions (all taken by the owner, 14 and 15 December 2026)

Where the owner accepted a written recommendation as it stood, the table says so. The log in the appendix has the owner's words and the evidence behind each one.

| ID | Decision | What was decided | Unblocks |
|---|---|---|---|
| D-1 | Strategy | USA nonprofit first (phase 1: at least 3,000 open jobs from the top 10 states plus DC; then 10,000; then 25,000 across all 50 states). International development and UN jobs stay, later in a separate tab. The 30 October growth plan is **on hold, not removed**. The beta launch is when the first top-ten states reach 3,000. Work both ATS boards and career pages (pilot about 20 organisations each way; the owner can supply lists). Brand "AidJobs" is final (D-15). **1 January 2027:** the US catalogue and homepage working direction is recorded (`us-catalogue-homepage-decisions-2027-01-01.md`, agreed for now) and does not yet replace this decision. | TD-02, TD-07 |
| D-2 | Meaning of 3,000 / 10,000 / 25,000 | Marketing-launch **gates**; the site stays live. "At least 100 per state" is a goal, not a rule. Accepted as recommended. | TD-06 targets |
| D-3 | What counts as an "open US nonprofit job" | Open, US-located, verified 501(c)(3), UN excluded, seen recently, **one count per real job** (D-8 safeguards). Remote US nonprofit jobs **count** (fully remote only). Jobs located abroad do not count (international tab later). Non-US humanitarian organisations without an EIN are international. **Owner decision, 31 December 2026:** "seen recently" means confirmed within 14 days, matching the hiding point of the per-job confirmation rule; the per-job build adds this and the exclusion of roster-like titles to `measure_us_nonprofit_share.py` (`per-job-check-trial-2026-12-30.md`, sections 8.10 and 10). | TD-02 |
| D-4 | Phase-1 states | CA, DC, NY, IL, MA, TX, PA, FL, WA, CO, MN. Next: VA, MD, GA, NC, OH, MI, OR, AZ. Fresh counts of eligible organisations to confirm (read-only). Keep searching until the target is reached. | TD-02, TD-06 |
| D-5 | "Nonprofit" | IRS 501(c)(3) charities, foundations and humanitarian organisations, proven by a stored EIN match. Not in phase 1: universities and schools, hospitals and health systems, 501(c)(6) trade associations, 501(c)(5) unions. | TD-02 |
| D-6 | International sources | Keep crawling what exists; stop onboarding new international sources. Accepted as recommended. **1 January 2027:** the US catalogue and homepage working direction is recorded (`us-catalogue-homepage-decisions-2027-01-01.md`, agreed for now) and does not yet replace this decision. | TD-06 |
| D-7 | Jobs with no deadline and jobs from sources not read | A temporary working end date of **60 days** from first seen, reviewed at 90 days of our own history; at that date re-check the employer page (gone: closed; still there: kept, reopened if it had closed). Hide jobs from a source with **no successful read** for **N=7** days (reversible; ok/warn with ≥1 admitted or observed row — not the same as a counting crawl). Roster-like postings (talent community, general application) are not counted. **Implemented (16 December 2026):** contract/docs W-69; code PR #541; production columns + backfill W-72. **Unread refine (17 December 2026):** counting-crawl-based suppress over-hid UN/IMPACT/BRC; owner approved successful-read definition + recovery unsuppress. **Owner decisions, 30 December 2026 (evening):** one per-job rule replaces the unread-source hiding and the 60-day re-check, and undated jobs are never removed for age alone. Today's rules stay in force until switch-on (`job-freshness-decisions-2026-12-30.md`, decisions 2 and 3). **Owner decision, 31 December 2026:** the contract section 6 amendment and the build plan are approved. A job unconfirmed for 7 days is checked on its own; closed jobs expire; a can't-tell job is hidden at 14 days and expires at 30. No working end date is used. The build keeps writing `working_end_at` and reuses the D-7 hidden marker. Target switch-on about 13 January 2027; D-7 stays if it slips, and after switch-on returns only through a separately approved change. Undated roster-like titles are also listed below other undated jobs in the Recommended order (`per-job-check-trial-2026-12-30.md`). | TD-02 |
| D-8 | Identity of a job | **Keep today's identity** (title plus cleaned apply link). Measured 15 December: 1.3% duplicates, none across sources. Add three safeguards (count de-duplication, duplicate rate per source with an alert above 3%, a warning when a second source is added for an organisation). Revisit a second key (the employer's id) above 3% or when cross-source duplicates appear. | TD-02 |
| D-9 | 404 versus true 410 | Keep 404. A true 410 is deferred until after this plan and only if still wanted. | TD-04 |
| D-10 | Server and database location | Do not decide yet: fix caching, measure from a US location, then decide. Accepted as recommended. | TD-06 |
| D-11 | Lightsail server snapshots | Yes (small monthly cost). Accepted as recommended. | TD-01 |
| D-12 | Frontend host | **Replaced 24 December 2026.** Production frontend is AWS Amplify Gen 3 app `aidjobs-frontend` in `us-east-1`, on Amplify Pro (USD 20 a month, overage off). Canonical site `https://www.aidjobs.co`. Apex `aidjobs.co` redirects 308 to www. Vercel Git is disconnected. The Vercel project is kept until the owner decides to remove it. Git auto-deploy failed for #605–#608 (reconnect did not fix it); restored 26 December 2026 when #609 auto-deployed both `aidjobs-frontend` and spare app `aidjobs-frontend-2`; cause unproved (public report aws-amplifygen3/amplifygen3#162 open). 21 December goal: notes-only and backend-only merges should not rebuild the website; Amplify Gen 3 does not currently skip those merges by path. The 14 December stay-on-Hobby choice is closed. | TD-06 |
| D-13 | The two protected files | Left as they are; not touched; not decided. Accepted as recommended. | TD-03 |
| D-14 | Lighter lane for docs-only PRs | Optional; not used unless the owner asks. Accepted as recommended. | TD-07 |
| D-15 | Brand name | "AidJobs" is final for now. Not technical. | marketing |
| D-16 | Missing country | Fix at the source: the location reader sets US only for unambiguous patterns ("City, ST" with a US state or DC code; "Remote (in the U.S.)"; a spelled-out state). Ambiguous places stay without a country. The employer is never used to decide. The existing rows (about 66 open jobs look US) are a separate hand-checked backfill with its own approval. The markup file keeps "no country, no markup". | TD-02 |
| D-17 | Parallel work | **Original (14 December 2026):** up to three chats may change code at the same time during the tech-debt period (amends the ledger rule of 3 November 2026), each in its own code area; production still takes one merge at a time. Section 4.2. **Amendment (16 December 2026):** one **control-room** chat owns TD sequencing, ledger updates and starting prompts (replaces three separate owner chats for TD). **Clarification (17 December 2026):** one **execution chat** does the work and may use multiple agents inside that chat only (not many parallel execution chats). File-area ownership in §4.2 remains the map for which code a build may touch; production still one merge at a time. | all |
| D-18 | Remote on the site | The Remote filter and badge show only fully remote jobs; hybrid is its own label. A visible change, built after a hand-labelled test of about 200 US jobs (T2-09). | TD-02 |


---

# PART 2. TD-00 BASELINE (the evidence the plan stands on)

This is the "specific, evidence-backed inventory" your engineer asked for, as a compact baseline. The per-finding detail with file locations is in Part 3.

## 2.1 Size and shape (measured by me, 14 December, at `f8c68acc`)

| Area | Files | Lines | Note |
|---|---|---|---|
| Backend `app/` | 44 | ~17,000 | routes, search, landings, admin, DB config |
| Backend `contracts/` | 31 | ~29,000 | ~19,900 are one generated place-name table; ~9,000 real logic |
| Backend `crawler_v2/` + `crawler/` | 28 | ~11,400 | readers, crawler |
| Backend `core/` | 23 | ~8,700 | about half unused |
| Backend `pipeline/` | 11 | ~2,100 | dormant |
| Backend `scripts/` | 79 | ~13,000 | 72 `.py`; many one-off or broken |
| Backend tests | about 144 files | ~49,000 | ~6,200 functions |
| Frontend (`app`, `components`, `lib`, `hooks`) | ~210 | ~32,000 | |
| `tools/survey` (outside the live system) | 41 | ~21,700 | |
| Docs | 268 | ~82,500 | ledger alone about 640 KB |

Complexity (non-test Python, 2,868 functions; my own script, approximate): 308 are over 50 lines, 101 over 100 lines, 173 have complexity ≥ 20, 40 have ≥ 40, 101 nest 5+ levels, 20 take more than 8 parameters. The worst: `save_jobs` (439 lines, complexity 99, nested 9 deep), `crawl_source` (436 lines), one reader function (complexity 111), `bulk_delete_jobs` (326 lines), `search_query` (37 parameters). 436 `except Exception` catches (23 do nothing with the error; 15 bare). About 3,900 of 6,200 functions have no type hints; the type checker is switched off.

## 2.2 Active production execution paths (the live map)

1. **Web**: AWS Amplify Gen 3 (Next.js on CloudFront, canonical `https://www.aidjobs.co`) → Caddy → one uvicorn worker (`main.py`) → PgBouncer (pool 14) → managed PostgreSQL 17. Search is served from an in-memory index. The unused Vercel project is kept only as the fallback.
2. **Crawl**: `scheduler_loop` (every 5 minutes, up to 20 sources per round, concurrency 1) → `run_source_with_lock` → reader (ATS feed / HTML / API / RSS) through `contracts/outbound.py` (the only crawler fetch path) → admission (Gate 11) → `persist_candidate` (the only intended job writer) → finish (lifecycle, expiry) → catalogue pass (title facts, landings, search index) → notify.
3. **Admin**: browser → Next.js proxy (47 files) → FastAPI behind the admin gate.
4. **Release**: merge to `main` → Amplify builds the production frontend; a GitHub Action SSHes to the server, merges, installs packages, restarts, and checks `/api/healthz` when backend paths change.
5. **Recovery**: provider 7-day point-in-time restore plus a weekly dump from the owner's PC.
6. **Detection**: UptimeRobot (3 monitors) plus 3 database alarms plus one daily crawl-health mail.

Production-dormant but present: `pipeline/` (switched off), `app/enrichment*`, `core/ai_*`, `app/pipeline_api.py` (`/_internal`), Meilisearch client, `crawler/plugins/` partly live.

## 2.3 The thirteen things your engineer asked TD-00 to find (where each is covered)

| Required item | Result | Detail |
|---|---|---|
| Every active production execution path | Mapped (2.2); eight runtime parts examined for failure | T6 |
| Unused and obsolete modules | About 6,600 backend lines; 13 broken scripts; 48 old notes; unused frontend files and `packages/` | T3 |
| Duplicate implementations | 7 definitions of "open"; identity; URL; dates; places; ATS hosts; text cleaning; 4+4 job mappers | T4 |
| Outdated API routes | 15 of 72 routes have no consumer found; 1 returns 410; 4 public ones are unused | T3, T8 |
| Unused database columns and tables | ~20 never-read jobs columns; ~10 never-written; tables with no code use; `jobs_side` | T3 |
| Dependencies no longer required | `tenacity`, `requests` (scripts only), `meilisearch`, `prometheus-client`, `python-dateutil` (via `dateparser`) | T3 |
| Circular dependencies | `public_search_index` ↔ `catalogue_rebuild`; `pipeline/*`; lazy cycles with `crawler_v2`; `core` ↔ `app` | T4 |
| Excessively complex functions | See 2.1 | T5 |
| Incomplete migrations | Gate 8 never applied; numbered runner + tracking live (W-70); D-7 DDL applied via W-72; held/ manifest and legacy production-only columns still outstanding (T1-05 Phase B / Gate 8) | T1 |
| Inconsistent environment settings | 56+ names, 15+ undocumented; aliases; `.nvmrc` 20 vs 24 | T1 |
| Test coverage gaps | 15–18 test files never run in CI; no render tests for key pages; no type check or build in frontend CI; no deploy-script tests | T1 |
| Performance bottlenecks | Section T6 | T6 |
| Documented vs implemented architecture | 18 contradictions (ledger vs code; contract still describes Meilisearch, Render, Supabase) | T7 |

## 2.4 Strengths to protect (do not break)

Outbound crawler policy (private-address and redirect checks, size and time caps, robots, no cookie jar); admin gate and the public-route allowlist test; error masking and log redaction; database role grants with a test that fails when code and grants drift; hash-locked backend dependencies; the secret guard (inside Cursor); one-writer persistence with ownership tests; the homepage safe-JSON escaper; a failed catalogue pass keeps the previous caches; strong crawl-run lifecycle and lock takeover tests; PgBouncer with rollback script.

## 2.5 Baseline changes since the engineer's review

AWS move done 13 December (Lightsail Singapore server, managed database, PgBouncer); Supabase paused; Render suspended. Classification freeze ended on 13 December, but nothing in this plan touches classification code. Line counts have grown (for example `PublicSite.tsx` 2,357; `readers.py` 1,780, not 1,496). The 14 medium Next.js advisories the ledger lists as open were fixed on 23 November (PR #198, open count 0); that ledger line is stale. The narrow freeze (merges to `main` and new source onboarding paused) was in force on 12 and 13 December and has ended; crawls continued and source growth continues. Restores of the weekly dump into disposable local databases were done during TD-00; the **hosted-recovery drill** (a throwaway Lightsail database or server restored from backup or snapshot) is part of T1-02 and T1-03 and needs the owner's approval before any resource is created. Fixed on 14 December 2026: Google markup that marked hybrid and unclear jobs as fully remote (W-59, PR #524, `fff2a027`); live resample of 150 pages: markup on 111 pages (was 126), TELECOMMUTE on 13 (was 44), no `ZZ` country; 12 of the 13 are clearly fully remote and 1 is borderline ("Istanbul or Remote").

---

# PART 3. THE PACKAGES

Each table row has: **ID** · what, in plain words · where (file, audit reference) · is it used in production · priority · recommended action · what must come first · regression risk. "Prod use" is Live / Dormant / Dead / Unknown.

## TD-01 Reproducibility and regression protection (first)

Goal: prove the system can be rebuilt, tested, released and undone, and recovered without relying on one server, one PC or one database.

| ID | What | Where / ref | Prod use | Pri | Action | Needs first | Regression risk |
|---|---|---|---|---|---|---|---|
| T1-01 | A merge goes live with no test gate, no rollback; packages are installed into the live environment before the restart; the health check passes even if the database or index is down; a failed deploy leaves new code running | `deploy-lightsail.yml`, `lightsail_deploy.sh:39-90`; OP-02, FM-05, ARCH-22, IF-19 (A) | Live | P0 | Build into a new release folder, check it imports, switch, restart, verify readiness (deployed commit, database, index), roll back automatically on failure; deploy only after CI is green for that commit | — | Medium (touches the deploy path); rehearse once on a throwaway |
| T1-02 | Backup is a Windows task on one PC, silent on failure, four tables excluded; SSH key in Downloads; restore never practised on AWS | `scripts/backup-aws-db.ps1`; OP-03, FM-32, ARCH-24, COST-11 (A + partly checked 14 Dec) | Live | P0 | Failure alert; second off-PC copy; decision on the 4 excluded tables; written restore runbook; **one timed restore drill** (ask first before creating anything). **Status (15 December 2026, ledger W-64): merged.** PR #533 at approved head `2560f3e448687b41d1864e5d05297dde3dd3057b`, squash `5dcc23543d2a037c779be3f8c46826b2277867f5`. Four tables stay excluded; Resend alerts + daily age check; S3 `aidjobs-db-backups` + put-only upload proved; Phase A local restore done; **Phase B Done 17 Dec 2026** (throwaway Lightsail `aidjobs-restore-drill`, 4,616/143, deleted same day; result note `t1-02-phase-b-result-2026-12-17.md`); SSH key under `aidjobs-backups\ssh\`; Interactive tasks re-registered from the main folder after merge; live `/var/lib/aidjobs` + `AIDJOBS_DATA_DIR` applied. | D-11 | None for the app |
| T1-03 | The server cannot be rebuilt from the repository (settings, Python, SSH hardening, certificates, swap, firewall live only on the host) | `infra/lightsail`; OP-01 (A) | Live | P0 | Bootstrap script plus encrypted settings template; prove it on a throwaway server (ask first); turn on snapshots | D-11 | Low (additive) |
| T1-04 | Repo database structure ≠ production (15+ columns, whole tables such as `jobs_side`); `schema.sql` is Supabase-era; CI builds only 4 tables; a restore would not match | `infra/schema.sql`, `tests/sql/crawl_schema.sql`; DM-03, IF-14, OP-06 (A) | Live | P0 | Read-only schema dump of production as a committed baseline; CI builds from baseline plus migrations; weekly drift diff; retire `schema.sql`. **Status (16 December 2026, ledger W-67): merged.** PR #540 at approved head `c4b01485af9d28e644416b00e0e87dbffca1fc34`, squash `a9f744d38b721ca92bb6846a28e3e42ce6d7c84e`. Baseline for CI/drift only; no production DDL. | Read-only DB check (Part 7, item 7) | Low |
| T1-05 | Database changes are hand-run, untracked, unordered, not tied to deploys; Gate 8 organisations never applied; a column-needing release can arrive first | `infra/migrations/*`; DM-04, OP-07, FM-09 (A) | Live | P1 | Numbered files, a tracking table, one runner (check/apply), run before restart. **Status (16 December 2026, ledger W-70 + W-72): merged and live.** PR #544 squash `fe289697`; W-72 (PR #545 `ca85af7b`) set `AIDJOBS_MIGRATE_DB_URL` to direct RDS :5432 and applied `w69_d7_first_seen`. Deploy order is **apply then check** (pre-apply check aborted first bootstrap; follow-up PR #548). Gate 8 organisations applied (#560); FK still held. | T1-04 | Medium |
| T1-06 | 15–18 backend test files never run in CI (list is hand-kept in two places; two public-page files are style-checked but never run) | `ci.yml:170,172`; OP-04, OP-05, DC-14, IF-05 (**V** for the two files) | Live code | P1 | Guard test that fails if a test file is in no list; run the two files now; fix, skip-with-reason or delete the rest. **Status (15 December 2026, ledger W-61): merged.** PR #528 at approved head `f1c022d978a3e53023659f868421faf50ef0748d`, squash commit `d47de5b3cd6e970267719cd0f02fdad2986de118`. Exactly 18 backend files had never run; 9 now run, 9 are excused in the guard with a written reason (nothing deleted; TD-03 and T4-05 decide). The two public-page files and four survey tests run in CI. Root `tests/` and the broken scripts are excused, not run. | — | Low |
| T1-07 | Frontend CI has no type check, no production build, no render tests for the main pages, and the sitemap, middleware and rate limiter are untested | `ci-frontend.yml`; OP-10, FE-23 (A) | Live | P1 | Add `tsc --noEmit` and `next build` against a stub backend; behaviour tests for search, job, landing, 404/error pages | — | Medium (may reveal existing errors) |
| T1-08 | No contract fixtures between backend and website: if a field is renamed, jobs vanish silently (the mapper drops them, the count check still passes) | `loadJobs.ts`; IF-03, IF-05 (A) | Live | P1 | Golden JSON for the 4 public shapes written by the backend and read by Jest; fail on dropped items | — | Low |
| T1-09 | Configuration: 56+ names, 15+ undocumented, aliases (`DATABASE_URL`, Meilisearch ×3), `load_dotenv()` after imports, `.nvmrc` 20 vs 24, Python on host unrecorded | OP-13, OP-14, ARCH-16..20, DC-07 (A) | Live | P2 | One settings module validated at start; alias table with deletion date; `.nvmrc` 24; deploy checks Python version | — | Low |
| T1-10 | Dependencies stale, no automatic update proposals; Python 3.11 ends October 2027; lock cut-off frozen at 3 Nov | OP-15, SEC-17 (A) | Live | P2 | Dependabot (grouped, weekly); monthly lock bump; Python upgrade plan | — | Medium per bump |
| T1-11 | Runbooks missing: rollback, incident triage, restore, server rebuild, secret rotation, takedown, certificate/DNS failure, disk or memory emergency, stopped scheduler | OP section (c) (A) | — | P1 | Write them as part of each item above | — | None |
| T1-12 | Local reproduction on a clean machine gives an approximate database, no docker-compose | README, OP-07 (A) | — | P2 | Use the T1-04 baseline for local setup | T1-04 | None |

Done when: a deliberately broken deploy rolls back by itself in a rehearsal; a missed backup sends an email; one restore into a scratch database is timed and written up; a throwaway server is rebuilt from the script; CI builds the database from the baseline; every test file is either run or has a written reason.

## TD-02 Data integrity and correctness

Goal: the numbers and facts on the site are true and traceable. Classification freeze respected (no sector/SDG/role-classification changes). For each issue: first write a regression fixture from a real failure, confirm the defect still exists (read-only), then fix.

| ID | What | Where / ref | Prod use | Pri | Action | Needs first | Regression risk |
|---|---|---|---|---|---|---|---|
| T2-01 | "Is this job open?" is defined 7 times, ~15 query copies, with different "today" and different use of `deleted_at`; surfaces can disagree | `title_facts_cache.py:25`, `landings.py:44`, `search.py`, `public_job.py:83`, `public_search_index.py:403`, `lib/site/jobs.ts:486`; ARCH-10, DM-05 (A) | Live | P0 | **Step 1** (merged 15 December 2026, PR #529, ledger W-63): parity test that runs one fixture set through all copies. **Step 2 done** (17 December 2026, PR #551, `d1c3c968`): `contracts/open_job.py` — status exactly `active`; Python `server_today` is the UTC day | — | Medium (golden-master counts before/after) |
| T2-02 | Jobs from paused, failing or half-read sources never close; 81% of open US jobs have no deadline (614 of 757); the open count includes dead jobs | `expiry.py`, `lifecycle.py`, `orchestrator.py`; CR-01, DM-07 (A; counts measured 14 Dec) | Live | P0 | **Done (ledger W-69 + W-72, D-7):** code #541; columns applied 16 December 2026 (`first_seen_at` / `working_end_at`; shelf_due=0 on apply; healthz `ca85af7b`). Working end 60 days from first seen; unread-source suppress N=7; daily mail D-7 counts; T2-20 backend date fields. To be replaced by the per-job confirmation rule (contract amendment of 31 December 2026; see D-7). | D-7, T2-01, T1-02 | High if wrong: DB-backed tests for paused, partial, empty and returning jobs; independent review |
| T2-03 | The daily expiry pass does not tell the search index and landings; they catch up only at the next crawl or hourly pass | `orchestrator.py:1489`; ARCH-08 (A) | Live | P1 | Trigger the same rebuild scheduler after the daily pass | — | Low |
| T2-04 | US state is not stored; derived at display time from the end of location text; only 75 of 545 US jobs reached a state page; traps (Georgia, Washington/DC, Kansas City, Portland, state codes that equal country codes) | `app/landings.py:110-225`, `contracts/countries.py:1097`; DM-01, CR-15 (A) | Live | P0 (for the strategy) | **PR1+PR2 done** (17 December 2026): held readers (#552); dry-run report; DDL promote (#554, `13d9ff47` — empty columns live). **PR3 in flight:** `backfill_us_state.py` (dry-run default / `--apply` as `aidjobs_app`) + landings catalog from stored `us_state` (no regex fallback). Production `--apply` + catalog rebuild need a separate owner approval after merge | T2-01, T1-02, T1-04, T1-05 | Medium |
| T2-05 | "Nonprofit" has no data behind it: free-text `org_type` plus a name pattern; no tax ID; `organisations` table never applied; for-profit employers on shared applicant systems can pass | `landings.py`, `contracts/us_nonprofit_cohort.py`, `gate8_*.sql`; DM-02, DOC-20 (A); investigate `t2-05-investigate-2026-12-17.md` | Live | P0 for any public "nonprofit" claim | **Plan approved 17 Dec 2026.** Slice A (#558). **Slice B Done (#560).** Readonly GRANT (#561). **Slice C Done** (#562 + `--apply`; 58 EIN). Grant file #563. **Slice D (this PR):** hubs/counts require verified EIN (`organisation_ein_verified`); no soft-pattern nonprofit claim; public `ein_verified` boolean only. Remaining: Gate 8 FK apply (held). | D-5, T1-02, T1-05 | Medium (counts will drop) |
| T2-06 | A source that goes silently empty is only a "warn"; never paused or flagged; infrastructure errors counted against sources can pause them for days with no retry | `simple_crawler.py:350`, `orchestrator.py:796`; CR-02, CR-12, FM-20 (A) | Live | P1 | "Zero jobs / sharp drop" line in the mail; three empty crawls = failure; separate infrastructure from source failures; weekly retry of paused sources | — | Low–medium |
| T2-07 | Identity: a changed title or URL makes a second open copy; the same job on an employer site and an applicant system would be two rows. **Measured 15 Dec (read-only):** 24 duplicate groups, 29 extra rows of 2,298 open (1.3%), none across sources; 33 closed rows re-keyed after title edits; 78% of open links already carry the employer's id; `duplicate_of` is empty everywhere | `contracts/identity.py`, `simple_crawler.py:450`; DM-06, ARCH-11, DC-20 (**V** counts) | Live | P1 | **Decided (D-8):** keep the identity as it is. Add: (1) the 3,000 count drops same organisation, title and place duplicates; (2) duplicate rate per source in the daily mail, alert above 3%; (3) the add-source flow warns when the organisation already has a source and the count removes cross-source duplicates; pin the algorithm (refuse to run on mismatch). Revisit a second key above 3% or when cross-source duplicates appear | D-8 | Low (no identity change); fixtures first |
| T2-08 | Apply-link health is not stored; dead links are not acted on. **PR1 Done 19 December 2026:** #596 `2424b7e7` applied empty `last_checked_at` / `link_status` (0/5381; no probe backfill). **PR2 Done 20 December 2026:** #600 `cd540fef` persist + admin review. **31 December 2026:** the per-job confirmation rule (contract §6) takes up scheduled checks and expiry for unconfirmed jobs only and reuses both columns. | `apply_link_probe.py`; DM-16 (A) | Live | P1 | Persist `last_checked_at` and `link_status`; use for review | T1-02, T1-05 | Low |
| T2-09 | Remote/hybrid/on-site is one yes/no (`is_remote` means remote, hybrid or home-based); `work_modality` is never written; the site's Remote filter and badge show hybrid as remote; the description-only detector misses negations ("does not offer fully remote positions") | `remote_modality.py`, `title_facts.py`, `search.py:846`; DM-09 (**V** by a hand read of 28 jobs) | Live | P1 | The Google-markup part is **done** (W-59). Still to do: a separate work-arrangement field (remote, hybrid, on-site, unknown) with strict detection (title or place says Remote, or explicit "fully" or "100% remote" with no negation, hybrid or office wording); label about 200 US jobs by hand and score the rule first; then the Remote filter and badge show only fully remote jobs and hybrid gets its own label (**D-18**, a visible change); treat "X or Remote" in a title or place as not fully remote | T1-02, T1-04, T1-05 | Medium (visible change) |
| T2-10 | A job-quality grade is not a publication rule (67% flagged, none "high"); 219 open jobs have no description | `core/data_quality.py`; DM-08 (A) | Live | P1 | Define a "publishable" rule (valid apply link, location or remote, description length, verified organisation); do not use today's flag as a gate | — | Medium |
| T2-11 | Salary is text only; the six number columns are written by nothing | `ats_feeds.py`, `search.py`; DM-10 (A) | Live | P2 | Parse into min/max/currency/period; keep the text | — | Low |
| T2-12 | "Only `persist.py` writes jobs" is not true: admin bulk delete (hard DELETE), source delete, crawler admin, enrichment (dead), `pipeline/` (dormant), ~9 scripts | IF-13 (A) | Live + Dead | P1 | List the allowed writers in the contract; route admin and script writes through a few named functions; delete the dead ones | T3 | Medium |
| T2-13 | `organisation_id` is never written for new jobs | `persist.py`, `organisations.lookup_organisation_id`; IF-15 (A) | Live | P1 | **Done in Slice D PR:** persist INSERT/NULL-fill writes `organisation_id`; `save_jobs` resolves from source or exact org name (no invent); admin source create/import looks up the same way. NULL-rate check still optional follow-on. | T2-05 | Low |
| T2-14 | Takedown: a table exists, nothing uses it; requests are an email; a deleted job returns on the next crawl | `schema.sql:290`; DM-11, SEC-06, OP-19 (A) | Live | P1 | Crawler checks a takedown list before saving; admin action; response-time rule | T1-02 | Medium (grants and code change together) |
| T2-15 | Deadlines: "rolling" vs "unknown" not stored; date text parsed by 3 live parsers | `deadline_text.py`, `simple_crawler.py:1488`; DM-16, ARCH-15 (A) | Live | P2 | One shared sample file; pin the results; remove dead parsers | — | Medium |
| T2-16 | Retention: no purge for raw pages, extraction logs, failed inserts, crawl logs; personal-data tables dormant | DM-18, SEC-06 (A) | Live | P1 | Documented retention; maintenance script; decision on dormant personal tables | T1-02 | Low |
| T2-17 | Columns/tables: ~20 `jobs` columns never read or written; ~10 read but never written; duplicate and missing indexes (`jobs.source_id`; `::text` casts defeat indexes); no CHECKs on `status`; no foreign keys on several ids | DM-12..14, EF-19, IF-16 (A) | Live | P2 | Confirm in production (read-only), archive, then drop; add indexes with EXPLAIN on a copy | T1-02, T1-04 | Medium |
| T2-18 | **Country gap:** 302 of 2,285 open jobs have no `country_iso`; 66 look US ("San Ramon, CA", "Remote (in the U.S.)"); others are not US or not places ("Noida, South Asia, IN" is India); two-letter state codes clash with country codes (CA, IN, DE, ID). Those jobs get no JobPosting markup, and the true US count is about 823, not 757 | location reader in `contracts/` (`countries.py`); **V** (read-only counts, 14 Dec) | Live | P1 | **Decided (D-16):** strict reader rule (unambiguous US patterns only); fixtures from the real strings; then a separate hand-checked backfill (about 66 first; the rest need a human check or a better source), shown to the owner before any write | T1-02 (restore drill), T2-04 | Medium (writes to the jobs database: own approval) |
| T2-19 | **Pay:** 417 of 757 open US jobs show a dollar amount and 302 a salary range in the text, but the `compensation_*` columns are empty and the site shows none; pay-transparency laws require a range in postings in CA, CO, CT, DC, HI, IL, ME, MD, MA, MN, NJ, NY, VT, VA, WA (8 of the 11 phase-1 jurisdictions; not legal advice) | `ats_feeds.py`, `public_job.py`; **V** (counts, 14 Dec) | Live | P1 | Extract pay from the employer's own ATS pay fields first, then strict text rules; show it on the page; emit `baseSalary` only for explicit figures (Google: the actual base salary, visible on the page, never an estimate) | T2-09, T1-05 | Low-medium |
| T2-20 | **No first-seen date field** and no own date for jobs without one: `datePosted` is the employer's date only (no markup without it) and `validThrough` is the deadline only | `jobPostingJsonLd.ts`, `public_job.py`; growth plan 4.4 | Live | P1 | **Done (W-69 backend + W-73 frontend, 16 December 2026):** store first seen / working end; JsonLd + visible page dates (PR #547 `9f9f1fec`). Columns live via W-72. **Owner decision, 30 December 2026 (evening):** jobs without a deadline no longer show an "Open until" date and send no `validThrough`; posting and first-seen dates stay (`job-freshness-decisions-2026-12-30.md`, decision 4; merged in #662 on 31 December 2026). The per-job build approved that day makes the public API return `valid_through` only from the employer's deadline and `working_end_at` as null. | T2-02, T1-02, T1-05 | Low |

## TD-03 Remove verified dead code

Rule: nothing is deleted on a file name. Each removal needs (1) a second import search, (2) a read-only check that production does not use it, (3) a green full test run, (4) the matching tests, tables and flags removed in the same change, (5) a separate PR.

| ID | What | Size | Where / ref | Prod use | Pri | Needs first |
|---|---|---|---|---|---|---|
| T3-01 | Old enrichment cluster (+ 4 tables, ~20 columns). **28 December 2026 (close-out X-3, #631 `57c2a59a`):** code deleted — `app/enrichment.py` and its eight helper modules, `app/ai_service.py`, `core/job_categorizer.py`, eight hand-run scripts, one test and the frontend batch proxy; the tables, columns and the four enrichment grants production still holds remain (a separate database step) | ~2,500 lines | `app/enrichment*.py`, `core/job_categorizer.py`; DC-01, DC-02 | Dead | P2 | Read-only count of enrichment columns; decide what happens to the "Trinity" filters |
| T3-02 | Dormant second extractor `pipeline/` and `core/rollout_config.py` | ~2,200 | `simple_crawler.py:3015-3038`; DC-03 | Dormant (flag off) | P2 | Confirm flag unset on host |
| T3-03 | Unreferenced AI and repair modules in `core/`. **Done 27 December 2026 (close-out X-1, #622 `4ed966fe`):** six modules deleted (1,877 lines); `core/secrets.py` stays until X-6; `core/job_categorizer.py` was deleted by X-3 (#631 `57c2a59a`, 28 December 2026) | ~1,900 | DC-04 | Dead | P2 | — |
| T3-04 | Meilisearch client, router, admin card, package, setup text | wired through `search.py` | DC-05, DOC-06 | Dead (key unset); **decision recorded 17 December 2026:** Meilisearch is removed — not used in production; public search is in-memory / PostgreSQL only. Docs/contract status notes updated; **code deletion** (client, router, admin card, package) is the remaining build step. **27 December 2026:** part 1 done by close-out X-2, #629 `02a3237d` (with T8-11): client, search branches, admin card and proxies, setup text and Meilisearch-only scripts. Part 2 (routes in `main.py`, `crawler_admin.py`, the `meilisearch` package) is X-7 (list in `debt-register.md`, close-out follow-ups). **30 December 2026: Done** — part 2 deleted by X-7, #657 `1b85f9ac` | P2 | Done (#629, #657) |
| T3-05 | 13 broken scripts, 19 one-off, 27 diagnostic | 72 `.py` | DC-16 | Dead | P3 | — |
| T3-06 | 48 backend notes, frontend leftovers, unused brand images | ~5,600 lines | DC-17, DC-18 | None | P3 | — |
| T3-07 | Frontend: `JobInspector`, `AdminTopBar`, `AdminViewContext`, `Toast`, `usePerformanceMonitor`, `lib/shortlist.ts`, `packages/`, a button calling a route that does not exist ("Backfill quality scores"), unused admin proxies for destructive actions | ~2,000 | FE-19, FE-20, DC-11 | Dead | P2 | — |
| T3-08 | Admin controls that do nothing: domain-policy and robots edits (crawler ignores them); `/status` reports wrong slots | — | CR-14, ARCH-30 | Misleading | P1 | Relabel or remove first |
| T3-09 | Routes with no consumer: `/api/search/parse`, `/autocomplete`, `/facets`, `/api/capabilities`, `/_internal/*`, several admin routes | 15 of 72 | IF-12, DC-22 | Unknown (external callers possible) | P1 (the two AI ones are T8-03) | Check access log on host |
| T3-10 | Unused dependencies: `tenacity`, `meilisearch`, `prometheus-client`, scripts-only `requests`; `runtime.txt`; two pyright configs | — | DC-24 | Dead | P3 | T3-04 |
| T3-11 | Always-fixed flags and settings: `EXTRACTION_GLOBAL_HEURISTICS`, `EXTRACTION_USE_NEW_EXTRACTOR`, `EXTRACTION_SMOKE_LIMIT`, `EXTRACTION_USE_STORAGE`. **29 December 2026 (close-out X-8, #650 `101deb9d`):** `EXTRACTION_GLOBAL_HEURISTICS` is a constant `True` in `contracts/identity.py` and no longer an environment setting; `use_global_heuristics` takes that constant. The contract section 7 wording can be aligned in a later contract amendment (not part of the 31 December 2026 amendment) | — | DC-19, DC-20 | Dead | P3 | T3-02 |
| T3-12 | Dead tables and shadow table `jobs_side`, lookup tables nobody reads, duplicate `find_earn` tables, `robots_cache` never written | ~10 tables | DM-13, DC-23 | Dead / reserved | P2 | Read-only row counts and last-write times; personal-data tables need your decision |

## TD-04 Simplify the architecture (finish the consolidation, no reset)

Your engineer's eight principles are kept. Status against each, with the gap:

| Principle | State today | Gap and item |
|---|---|---|
| One authoritative database | Done (Lightsail PostgreSQL; Supabase paused) | Baseline merged (W-67) → weekly drift / retire schema.sql / T1-12 local DB still open |
| One crawl orchestrator | Done, but the same process also runs admin crawls and the web API | T6-04 (process split) |
| One vacancy persistence contract | `persist.py` is the main writer; several others exist | T2-12 |
| One shared outbound request policy | Strong for crawler traffic. One gap: `feedparser.parse(text)` may treat text as a URL | T8-09 |
| One authoritative public search behaviour | In-memory index plus a dead Meilisearch path plus an SQL fallback with different rules | T4-05 |
| One source of truth for classification rules | Python and TypeScript mirrors; only countries has a parity test | T4-04 |
| One admin authentication system | Yes (one shared password, no revocation) | T8-05 |
| One current-state architecture document | No | T7-01 |

| ID | What | Where / ref | Prod use | Pri | Action | Needs first | Regression risk |
|---|---|---|---|---|---|---|---|
| T4-01 | `core` and `crawler_v2` import upward into `app`; `contracts` mixes pure rules with network and SQL; lazy imports hide cycles; `public_search_index` ↔ `catalogue_rebuild` | ARCH-01..04 (A) | Live | P2 | Move shared helpers down; a test that lists lazy imports; small public interface for the index (`replace`, `drop`, `snapshot`); optionally split `contracts` into rules/store/net | T1-06 | Medium |
| T4-02 | Router imports fail quietly: a broken admin or public router means missing routes and a green health check; optional crawler parts (strategy selector, quality scorer, logger) silently dropped | `main.py:177-217`, `simple_crawler.py:470-506`; ARCH-05, ARCH-12, SEC-19 (A) | Live | P1 | Fail startup in production on router import errors; record degraded parts on the run | — | Low |
| T4-03 | Backend answers are hand-built dictionaries (no response models, docs off in production); 4 backend projections vs 4 frontend mappers (+ ~19 inline admin types); 7 error shapes; failures reported as HTTP 200 | IF-04, IF-08, IF-09, ARCH-14 (A) | Live | P1 | Pydantic models for the 4 public shapes; generate TypeScript from the committed OpenAPI file; one error shape; written status-code policy (5xx for failure, 503 + Retry-After for warming; admin "already locked" = 409) | T1-08 | Medium |
| T4-04 | Rule mirrors between Python and TypeScript with no test: job and landing URL builders, text matching, facts, ISO3, admin schedule, sectors, closing-soon, nonprofit | IF-06, ARCH-34 (A) | Live | P1 (URL pairs) / P2 | Shared JSON vector files read by both sides; or serve the lists from the backend | — | Low |
| T4-05 | Search code has three engines in one 2,085-line file; 37 parameters re-declared; SQL fallback uses different rules and is unbounded. **30 December 2026:** close-out X-7, #657 `1b85f9ac`, routes every query to the index and deletes the legacy SQL search | `search.py`; ARCH-27, DC-05, EF-14 (A) | Live (in-memory index serves the site); others Dead/Unknown | P1 | Confirm which engine serves traffic; route all queries to the index; delete the rest; typed `SearchParams` model | T1-06, T3-04 | Medium |
| T4-06 | Two normaliser families, 3 live date parsers, 7 ATS-host detectors (a new ATS needs 3–4 edits), several URL canonicalisers | DC-21, ARCH-13, ARCH-15 (A) | Live + Dead | P2 | Consolidate after golden-master tests; one ATS host table with a parity test | T1-06 | Medium–high (identity) |
| T4-07 | Settings: no schema, scattered reads (see T1-09) | ARCH-17 (A) | Live | P2 | One settings module | T1-09 | Low |
| T4-08 | Admin through 3 hops (45 near-identical proxy files) | ARCH-33 (A) | Live | P3 | One catch-all route with an explicit allow-list | — | Medium |
| T4-09 | Names that mislead (`render_build.sh`, `crawler/plugins`, `crawler_v2`, `app`/`core`/`contracts`, `pipeline/`, `packages/`, `metrics.py`, two `data_quality.py`) | ARCH-29 (A) | — | P2 | A rename plan, one mechanical PR per rename, after TD-03 | T3 | Low |
| T4-10 | Two competing token systems and a broken colour mapping under the public site | UX-D-01 (A) | Live | P3 | Delete the unused set when the admin migration (UX-19..21) happens | — | Low |

## TD-05 Modularise oversized files (one at a time, same behaviour, no new features in the same PR)

| File | Lines | Why it matters | Safe order and protection | Pri |
|---|---|---|---|---|
| `crawler_v2/simple_crawler.py` | 3,385 | `save_jobs` (439 lines, complexity 99), `crawl_source` (436), five page-walk strategies, deadline parser | 1) pure functions (`place_job`, `_parse_deadline`, `_listing_outcome`); 2) the five walks (best test cover); 3) extraction rules (add fixtures for tables, divs, links first: none today); 4) `save_jobs` into `save.py` (tests: `test_crawl_ownership`, `test_gate4_persist`, `test_reliability_persist`); 5) `crawl_source` | P1 (before more sources are added) |
| `orchestrator.py` | 1,904 | Scheduling math, DB connect, selection, locks, finish, recovery, manual runs, UNICEF routine | Pure scheduling first; `_due_sources`, `_optimize_time_of_day`, `_get_db_conn` have no tests (add first); lock/finish/recovery **last**, under `test_crawl_ownership` | P1, high risk, independent review |
| `crawler_v2/readers.py` | 1,780 | 20+ readers | One module per ATS under `readers/`; fixtures exist | P2 |
| `app/search.py` | 2,085 | 3 engines | After T4-05 | P1 |
| `app/crawler_admin.py` | 1,683 | 7 routers, a migration route | Split by router; blocking calls fixed as part of T6 | P2 |
| `components/site/PublicSite.tsx` | 2,357 | 23 useState, 12 useEffect; 118 inline styles; tests read the file as text | First replace string-matching tests with behaviour tests; then extract rows, sheets, filters, hooks | P1 (after tests) |
| `app/admin/sources/page.tsx` | 2,487 | 40 useState, 15 fetches; no tests | Hooks and modals out; screenshot tests first | P2 |
| `app/admin/jobs/page.tsx` | 1,307 | destructive actions | `admin-jobs-bulk-delete` tests exist | P2 |
| `core/org_focus.py` | 1,863 | A hard-coded profile per source; a code release per source batch | Do not restart classification; test that a missing entry degrades safely; later move to data | P2 |
| `site.css`, `SideMenu.tsx`, `useDiscoveryList.ts`, `app/job_management.py` (`bulk_delete_jobs` 326 lines), `app/sources.py` | 1,400 / 590 / 565 / 1,226 / 1,188 | Mixed concerns | After the above | P3 |

Rule from the audits: where tests currently read a source file as text, rewrite them as behaviour tests first, otherwise a split breaks them without catching a real regression.

## TD-06 Performance, reliability, capacity and operations

Goal: the system keeps working, and tells us when it does not, at 3,000, 10,000 and 25,000 jobs. This package absorbs the efficiency, failure-mode and cost audits. Resource incidents (like December's egress) are designed out by guardrails (6.3), not fixed afterwards.

### 6.1 Silent failures and launch risks (do first within TD-06)

| ID | What | Where / ref | Prod use | Pri | Action | Needs first | Regression risk |
|---|---|---|---|---|---|---|---|
| T6-01 | A database error or pool exhaustion becomes "job not found" (404) and may be cached for 10 minutes. **Status (15 December 2026, ledger W-68): merged** with T6-07 as PR #539 at approved head `a81d5b5b9dbc13a58266b3261a7af42edffcbc1d`, squash `9166a0ac19294449d69e2cb69a4dc42e5f4e1e4b`. | `search.py` / `main.py` job-by-id routes; job page `revalidate 600`; FM-03, IF-01, EF-08 (A; Vercel 404 caching **U**) | Live | P0 | Backend returns 503 for errors and keeps 404 (no such job) and 410 (gone, already so in `main.py`); the job page keeps turning 410 into a 404 (D-9); website throws on 5xx so the last good page stays; test all three | — | Low |
| T6-02 | Landing, job, org and hub pages would store an "unavailable, noindex" page as a normal page for 10 minutes if the backend fails while they rebuild. **Coupled hazard, confirmed 14 Dec:** invisible today only because the pages are uncached (T6-05); once T6-05 is fixed, a backend 500 renders "Temporarily unavailable" with HTTP 200 and it is cached (`s-maxage=600`, stale-while-revalidate about a year). **Done 15 December 2026 (ledger W-65):** merged as PR #532 (`b0882ede`) at approved head `67340ba5`; live HIT on job, country and state.** | `lib/site/landingRoute.tsx` (error → throw in page and `generateMetadata`), `landings.ts`; FM-02, FE-08 (**V** locally with a mock backend) | Live | P0 (must ship with T6-05) | Throw on backend failure (in the page and in `generateMetadata`) so Next keeps the previous good page; 404 only for missing; tests for the 200, 404 and 500 paths | T6-05 (same PR) | Low |
| T6-03 | A cold landing catalogue is built on the server's main thread, freezing everyone including the health check | `landings.py:641-650`; FM-04, EF-03 (A) | Live | P0 | Serve 503 + Retry-After while warming, or build in a background thread with single-flight | — | Low |
| T6-04 | All visitors may share one abuse-limiter bucket (the backend sees Vercel's address); 429 is retried by the website; sitemap competes for the same 120/min | `rate_limit.py`, `Caddyfile`; EF-01, SEC-03, FM-14, COST-06 (A; real address **U**) | Live | P0 (verify first) | Read-only check of the address in the log; trusted client-address header with a shared secret; separate limit for the website's own servers; remove 429 retry without jitter; test | — | Low |
| T6-05 | Job, state, country, org, hub, sector, role and function pages are rendered on every visit (`Cache-Control: private, no-store`, MISS) although the code sets `revalidate = 600`; only home and About are cached. **Cause confirmed (14 Dec, reproduced locally):** every route with a dynamic segment is built as dynamic because none exports `generateStaticParams`; adding `export function generateStaticParams() { return []; }` makes the route cached (MISS, then HIT). The fetch timeout is not the cause. **Done 15 December 2026 (ledger W-65):** merged as PR #532 (`b0882ede`) at approved head `67340ba5`; local build ● SSG; live HIT on job, country and state; T6-25 remains a follow-up (Hobby emails only).** | `app/(site)/**/page.tsx`; **V** (live headers; local build) | Live | P1 (before launch; ships with T6-02) | Add `generateStaticParams` to the eight dynamic routes **and** make the error case throw (T6-02) in the same change; confirm HIT at the edge on the live site; Vercel usage alert (T6-25) | T6-02 (same PR) | Low, but only together with T6-02 |
| T6-06 | Sitemap loses every job above 5,000 or if any one fetch fails; builds by paging the search API (250 calls at 25,000) | `loadJobs.ts:6,259,270`, `sitemap.ts`; FE-01, IF-02, SEO-01 (**V**) | Live | P0 (before 5,000 open jobs) | Light dedicated feed (id, slug inputs, last-seen); sitemap index of ≤10,000 URLs per file; keep the last good sitemap on failure; alert if zero jobs | — | Low |
| T6-07 | Landing-error bug: `log_failure("…", e, request=request)` has the wrong arguments, so the intended error never runs. **Status (15 December 2026, ledger W-68): merged** with T6-01 as PR #539 (squash `9166a0ac19294449d69e2cb69a4dc42e5f4e1e4b`). | `main.py` landing routes (**V**); IF-10, SEC-21 | Live | P1 (audits split P0/P3; trivial, bundle with T6-01) | Fix both calls; test the failure branch | — | Very low |
| T6-08 | Two public search routes run blocking AI calls inside the async loop, with no body cap and no caller; if the AI key were set, a few calls could freeze the server and spend money. **Done 19 December 2026:** #595 `7fc0ef46` deleted both routes; live parse/autocomplete **404**; facets kept. | `main.py:388, 433` (**V** shape); EF-02, FM-11, SEC-05, COST-08 | Live (key U) | P1 (P0 if key set) | Delete both routes; check key with `env_check`; cap spend at the provider before any key | — | Very low |
| T6-09 | Search/facets failures return "ok, zero results"; sitemap swallows errors; a frontend build during a backend outage can bake a job-less home | `search.py:1121`, `sitemap.ts`, `publicStats.ts`; FM-26, FM-29, FM-30 (A) | Live | P1 | Explicit 503; keep last sitemap; fail or skip the build page on backend outage | T4-03 | Low |

### 6.2 Efficiency, capacity and the single process

| ID | What | Where / ref | Pri | Action | Needs first | Regression risk |
|---|---|---|---|---|---|---|
| T6-10 | Everything in one process and one worker; nothing stops a second worker from duplicating the scheduler, pacing and caches | `main.py`, `orchestrator.py`; ARCH-07, COST-01, FM root cause 1 (A) | P1 (a hard gate before 10,000 jobs) | Short: an advisory-lock guard and a written rule. Long: a separate worker process with a request queue for manual crawls and shared politeness limits | T6-13, T6-15 | High (design change) |
| T6-11 | Deploys: the API is unreachable for ~20–70 s (estimate) because the port opens only after loading; Caddy has no retry; each restart resets limiter, Google quota and interrupts crawls | `main.py:54-97`, `Caddyfile`; FM-01, FM-07, FM-25, COST-10 (A) | P1 | Open the port first, warm in the background, report readiness; Caddy retry window; drain flag so a deploy waits for a crawl round; `TimeoutStopSec`. **Google quota persistence** (Pacific day + durable queue under `AIDJOBS_DATA_DIR`) **Done 15 December 2026 (ledger W-66):** merged as PR #531 (`5e6477e8`) at approved head `f07fdf0e`; Deploy Lightsail success; `AIDJOBS_DATA_DIR` live at `/var/lib/aidjobs`; the rest of T6-11 stays chat 1 / chat 2 as in §4.2 | T1-01 | Medium |
| T6-12 | A restart re-reads every description (87 s at 2,400 jobs, projected ~15 min at 25,000) because facts are not stored; each catalogue pass hashes every description and can run every 5 minutes | `title_facts_cache.py`, `catalogue_rebuild.py`; EF-05, EF-06, FM-24, CR-06 (A, measured 12 Dec at 2.4k) | P1 | Store derived facts and a content digest with the job at crawl time; incremental passes on a change cursor; pass duration measured and adaptive gap | T2-17, T1-05 | Medium (equality test: incremental = full rebuild) |
| T6-13 | Blocking calls inside async routes: admin handlers use psycopg2 with no connect timeout and `time.sleep`; crawler's `_previous_kept_row` on the loop; cold-path catalogue; AI | `crawler_admin.py`, `job_management.py`, `simple_crawler.py:3239`; EF-04, FM-10, FM-12 (A) | P1 | Make them `def` or `to_thread`, central `connect_timeout`, batch bulk deletes; an AST test that fails on blocking work in `async def` routes | — | Low–medium |
| T6-14 | One small shared thread pool (~6) runs everything; timeouts abandon the wait but not the thread; statement timeout (60 s) outlives the callers' timeouts (20–30 s) | `search.py:48`; FM-13, FM-16 (A) | P1 | Separate bounded pools by workload; public statement timeout ~10 s | — | Low |
| T6-15 | Database connections: ~110 sites open their own, ~40 may not close, no overall cap, pool 14 vs app limit 15; a direct script connection takes the spare; public paths fail after 1 s. **27 December 2026 (close-out S-1, #624 `d4d09485`):** connections reused inside `db_connect` with budgets (public 5, crawler 4, catalogue 2); live, database logins fell from about 150–200 an hour to about 30–40 an hour with zero pool wait timeouts | `db_connect.py`; EF-07, EF-15, FM-15, IF-16 (A) | P1 | One connection helper with timeout and guaranteed close; a process-wide budget with reserved public slots; alarm at 10 used | — | Low |
| T6-16 | Unlimited public reads each open a connection: facets, whole-job route, SQL search with no cap on `q` or `page` | `main.py:381,512`; EF-14, SEC-04 (A) | P1 | Send queries to the index; cache or limit; cap `q` (200) and `page`; remove legacy routes | T3-09 | Low |
| T6-17 | Scheduler cost: loads and scores every due source (3 slow queries each; `source_id::text` defeats the index; no index on `jobs.source_id`); fixed 5-minute sleep; bulk activation backlog; round blocks the daily pass and mail. **27 December 2026:** typed ids in `source_health.py` done (close-out C-2, #620 `6f12e589`); the `jobs.source_id` index is built on production (held in C-1, #623 `2b5268eb`; promoted and applied by #626 `20b00c3d`, verified valid); SQL due-source pick, wake-on-due and separate daily tasks remained then (C-6, C-7). **30 December 2026:** SQL due-source pick and wake-on-due done (C-6, #656 `1c45e32f`); daily pass, paused retry and mail in their own task (C-7, #660 `72ca124c`) | `orchestrator.py:424-481`, `source_health.py`; CR-03, EF-09, FM-19, FM-17 (A) | P1 | Pick due sources in SQL first; typed ids; index; wake on next due time; separate tasks for the daily pass and mail; staggered activation | T2-17 | Medium (add scheduler tests first) |
| T6-18 | Crawl capacity: Workday boards >480 jobs never complete; Greenhouse boards re-fetch details each crawl; own-site pages capped at 40 per crawl; throughput ~440–1,900 sources a day. **26 December 2026 (Step 1 live measure): not a problem** — Greenhouse detail re-fetch of saved jobs, Workday boards over 480 jobs (live boards have 78 and 16), and the 40-page own-site cap. Throughput (about 600–900 sources fresh daily) continues under `td-closeout-plan-2026-12-26.md`; the Workday budget change is parked until a US Workday board over 400 jobs is onboarded (its 600-job fixture is written in T-1) | `outbound.py:140`, `readers.py:155`, `job_pages.py`; CR-04, CR-05, CR-08 (A) | P1 | Per-ATS budgets; skip details for saved jobs; adaptive page cap; US own-site fixtures **before** the state waves | — | Medium |
| T6-19 | Crawl saves: one transaction with a savepoint per job, per-job reads of full descriptions, hash collision stops the run counting | `simple_crawler.py:1652`, `persist.py:139`; CR-13, EF-10 (A) | P2 | Batch hash lookup, chunked commits, treat unique violations as "matched" | T5 save split | Medium–high |
| T6-20 | Onboarding is one source at a time; no bulk import or auto-probe; ATS detected only from the URL | `sources.py`; CR-09 (A) | P1 | Bulk import to pending sources; auto-probe; staggered activate | — | Medium |
| T6-21 | Memory: no ceiling or alarm; estimates 17–36 MB (3k) to 140–300 MB (25k) for the index, doubled during a rebuild; swap hides trouble | EF-12, FM-34 (**ESTIMATE**) | P1 | `MemoryMax`, alarm, CI memory-per-job test | G4 | Low |
| T6-22 | Raw HTML and logs have no retention; disk can fill silently | `html_storage.py`; DC-06, CR-10, FM-33 (A, size **U**) | P1 | Retention (14 days), journald limit, disk alarm | — | Low |
| T6-23 | Per-job work on the website. **Done 20 December 2026:** #602 `f74130f5` ISR caching close-out. | `layout.tsx:63`, `useDiscoveryList.ts`; FE-02..06 (A) | P1 | Share one cached fetch; cache stats; render list once; stop hiding the page before JavaScript; 16 px input | T6-05 | Low–medium |
| T6-24 | Where the server lives: pages render in Virginia, server and database are in Singapore | **V** (`X-Vercel-Id`, server IP) | P1 (decision D-10) | After T6-05 and a US-location measurement | D-10 | High if moved |
| T6-25 | Frontend plan and quotas. The 14 December Vercel Hobby readings stay as history. **D-12 replaced 24 December 2026:** production frontend is Amplify Gen 3 on Amplify Pro (USD 20 a month, overage off). Watch Amplify usage on the monthly review. The unused Vercel project is kept only as the fallback. | COST-03, COST-04 (**V** plan and usage read 14 Dec) | P1 | **Decided (D-12, 24 December 2026):** Amplify Gen 3 production; Amplify Pro; Vercel Git disconnected; Vercel project kept until the owner decides to remove it | D-12 | None |

### 6.3 Guardrails (efficiency by design)

| ID | Guardrail | What it stops |
|---|---|---|
| G1 | Resource budget (a page that states rows, bytes, time, memory, connections per route, crawl and pass at 3k/10k/25k; tests read it) | "It worked at 2,000" surprises |
| G2 | Database meter: statements, rows, bytes per caller, warn on breach | A repeat of the December full-catalogue read |
| G3 | Query lint test: no whole descriptions where not needed, no unbounded `jobs` reads, no `source_id::text =` | Expensive queries slipping in |
| G4 | Synthetic scale test: 25,000 fake jobs for index time, memory per job, page size (no database needed) | Memory growth |
| G5 | Event-loop guard: AST test for blocking work in async routes + runtime lag alarm | Server freezes |
| G6 | Connection budget with reserved public slots | Pool exhaustion |
| G7 | Incremental model (stored facts, change cursor) | Restart and pass cost growing with catalogue |
| G8 | Telemetry and alerts: RSS, index age, pass duration, lag, connections, 429s, database transfer per day, backup age, crawler heartbeat, sitemap size; added to the daily mail and provider alarms | Silent failures |
| G9 | Cache policy per public route declared and tested; trusted client address | Uncached or mis-limited routes |
| G10 | Retire unused rebuild functions | Unthrottled repeat of old bugs |

Standing rule: no later change may add a database read, a public route or a background loop without its line in the resource budget.

### 6.4 Targets and tests (to be tuned after the first measurement)

Measured on synthetic datasets of 3,000, 10,000 and 25,000 jobs (not production counts): search and filter latency under concurrent requests and during an active crawl; index rebuild time; memory; connection use; scheduler delay; recovery after restart and after a kill in the middle of a crawl; sitemap completeness; page speed on the main page types (lab on a quiet machine plus real-visitor data via Vercel Speed Insights). Working targets: search 95th percentile fast during a crawl; cached page response ≤ 200 ms; uncached 95th percentile ≤ 1.5 s; service memory under an agreed ceiling (about 1.5 GB) with an alarm; connections under the cap with reserved public slots; the sitemap holds 100% of open jobs.

## TD-07 Documentation and operational simplification

| ID | What | Where / ref | Pri | Action | Regression risk |
|---|---|---|---|---|---|
| T7-01 | The ledger is about 640 KB (~160k tokens); AGENTS.md says to read it first; its "current state" says Supabase, 86 sources, `ILIKE` search; same facts 3–4 times; W-57 has two meanings; a broken table row | DOC-01, 02, 09, 10 (A) | P0 (docs only) | Short current-state page, a decisions file, an active ledger of open W-IDs, an archive with an index so every W-number still resolves; docs checker in CI | None |
| T7-02 | The USA-first strategy and the 404-versus-410 change are recorded nowhere official outside this plan (D-1, D-9), and "Meilisearch removed" was open (T3-04); contract still describes Meilisearch, Render, Supabase; README said "A job site"; growth plan still international-first in §7; "current order" in AGENTS.md was stale. **Done (16 December 2026, PR #546):** squash `b9c7b6d8` — AGENTS.md current order, TD plan status, ledger merges, contract status header, README platform language, and a growth-plan supersession note. **T3-04 decision recorded (17 December 2026):** Meilisearch is removed (not used in production; in-memory / PostgreSQL search only) — status notes in this plan, the ledger, and the contract. **Still open:** dead Meilisearch code deletion (remaining T3-04 build); deeper contract body rewrite (later TD-07). | DOC-03..08, 15 (A) | P0 (docs only) | Record D-1..D-9; amend with a status header; rewrite the current-order paragraph | None |
| T7-03 | The debt itself has no register; date-triggered obligations are buried | DOC-22, 23 | P1 | This plan becomes the active register (monthly review, accepted risks with expiry) | None |
| T7-04 | Backend notes (48), security plan (316 KB, finished), reader and wave plans, historical runbooks | DOC-12, 17 | P2 | Archive with an index; keep one-page security posture | None |
| T7-05 | Process cost (up to four approvals per change, 640 KB read) | OP-22, DOC-16 | P2 | Keep the approvals that protect quality; automate mechanical checks (link check, test-list guard, env-name guard, "what is deployed" from the health endpoint); optional light lane for docs-only PRs (D-14) | None |
| T7-06 | Required current documents (your engineer's list): current architecture; development and deployment guide; operations and incident recovery; active debt register; data quality standards; testing strategy; ledger | — | P1 | Produce as the outputs of TD-01, TD-02, TD-06 | None |

## TD-08 Security and trust boundaries (new package; the engineer's P0 definition names security but no package covers it)

| ID | What | Where / ref | Prod use | Pri | Action | Needs first | Regression risk |
|---|---|---|---|---|---|---|---|
| T8-01 | **Employer text can break out of the structured-data script on job and landing pages (stored XSS).** The unsafe sinks use plain `JSON.stringify`; the homepage seed uses a safe escaper | `app/(site)/jobs/[slugId]/page.tsx:100`, `lib/site/landingRoute.tsx:82`, (+ fixed-data sinks at `app/(site)/layout.tsx:104,108`); SEC-01, SEO-02 (**V** sinks; whether live data contains `</script` **U**) | Live | P0 — **urgent, separate small PR** | One escaper helper (`<`, `>`, `&`, U+2028/9) for all four sites; tests with `</script>` in title, org, location, description; a lint rule against raw `JSON.stringify` in `dangerouslySetInnerHTML`. First, a read-only aggregate count on live data. **Done 15 December 2026 (ledger W-60):** merged as PR #527 (`a96cf312`) at approved head `e1291968`; live check passed. The live count was 0 of 4,692 jobs (0 of 2,326 open) for `</script`, `<script` and `<!--` in the four fields.** | — | Very low |
| T8-02 | No security headers or content-security policy. **Status (16 December 2026, ledger W-71): merged.** PR #543 at approved head `aa1a80a3d2d199ba49f99999e72adb13c86bbe53`, squash `1936413b59a72829ac7c4cbe9e29311b0c96d5f3`. Baseline four headers in `next.config.js`; CSP is `frame-ancestors 'none'` only; nonce/report-only deferred. | `next.config.js`, `middleware.ts`; SEC-02 (A) | Live | P1 | Now: nosniff, frame-ancestors none, Referrer-Policy, Permissions-Policy; then a nonce CSP, report-only first | T8-01 | Medium for CSP |
| T8-03 | Public AI routes (see T6-08). **Done 19 December 2026:** #595 `7fc0ef46` deleted unused public parse/autocomplete. | SEC-05 | Live | P1 | Delete | — | Very low |
| T8-04 | Unlimited public routes against a 14-slot pool; API server reachable directly without a CDN or firewall | SEC-04 | Live | P1 | Limits, caches, concurrency cap; firewall or CDN | T6-15 | Low |
| T8-05 | Admin: one shared password, no revocation (sessions last 8 h), a non-ASCII password causes an error; no second layer against cross-site requests; attempts only rate-limited | `admin_auth.py`, `lib/adminSession.ts`; SEC-12, SEC-13 (A) | Live | P2 | Byte-safe compare; server-side session version; origin check in the proxy; alert on failures; optional MFA or IP allow-list | T6-04 | Low |
| T8-06 | Privacy: notice does not match data flows (Vercel Analytics also on `/admin`, OpenRouter, Resend, Google/IndexNow, AWS); no access/deletion/opt-out process; search text and IPs in logs; dormant personal-data tables | `privacy/page.tsx`, `app/layout.tsx:37`; SEC-06, SEC-07, SEC-16 (A) | Live | P1 | Processor inventory (for counsel); stop analytics on `/admin`; disable access-log query strings; journald retention; decision on dormant tables; legal wording is yours | — | Low |
| T8-07 | Deploy trust chain: any server key accepted on each run; a sudo-capable login; no approval gate; no branch protection (free plan); actions pinned by tag; possible default server key | `deploy-lightsail.yml`; SEC-08, OP-12 (A) | Live | P1 | Pinned host key; dedicated restricted deploy key and narrow sudoers; GitHub environment with approval; actions pinned by commit | — | Low–medium |
| T8-08 | Host leftovers and exposure: cutover secrets and dumps on the server, Supabase copy (with personal tables) still held, PgBouncer password in plaintext file, Caddy and systemd minimal (no `request_body` limit, no sandbox options, `/_internal/*` reachable) | `infra/aws/*`, `infra/pgbouncer`, `Caddyfile`; SEC-14, SEC-15 (A, host **U**) | Live | P2 | Delete leftovers after 20 Dec; deletion date for Supabase (needs your approval); headers and limits in Caddy; sandbox options | — | Low |
| T8-09 | RSS reader `feedparser.parse(text)` may treat a string as a URL: bypasses the outbound policy | `readers.py:159`, `crawler/plugins/un_careers_feed.py:94`, `crawler_v2/rss_crawler.py:80`; SEC-09 (A) | Live | P2 | Pass bytes; test with a URL-shaped body | — | Very low |
| T8-10 | `apply_url` scheme not enforced at ingest or render | `validate.py`; SEC-10 (A) | Live | P2 | Allow only http(s) at admission and render | — | Low |
| T8-11 | Meilisearch filter built from visitor input (dead path). **27 December 2026: Done** — deleted by close-out X-2, #629 `02a3237d` | `search.py:765-846`; SEC-11 | Dead/U | P2 | Delete with T3-04 | T3-04 | — |
| T8-12 | Secrets tooling works only inside Cursor; `.gitignore` lacks `*.pem`, `*.dump`; history scan covers only new commits; guard patterns mention Render/Supabase | SEC-18 (A) | Dev | P2 | Ignore patterns; one full-history scan; update patterns for AWS | — | None |
| T8-13 | Supply chain: no Dependabot; npm gate fails only on high; `.nvmrc`; three accepted dev-tool advisories due 1 Feb 2027 | SEC-17 | Live | P2 | See T1-10 | — | — |
| T8-14 | Small disclosures and hardening: `git_sha` in health; `source_id`, `status`, `deleted_at` in the public job; raw HTML `retrieve/delete` path containment; `xml.etree` → `defusedxml`; fuzz long inputs; PATCH missing from CORS | SEC-20, 22..24; IF-20 | Live | P3 | Batch | — | Low |

---

# PART 4. SEQUENCE, DEPENDENCIES AND HOW EACH STEP IS PROVED

## 4.1 Order with dependencies

```
Docs-only (parallel, any time):  T7-02 record decisions → T7-01 ledger split → T7-03 register
Urgent, alone:                    T8-01 safe structured data (own small PR)
TD-01  T1-06 test guard ─┬─ T1-07 front-end CI ─ T1-08 contract fixtures
                         ├─ T1-04 schema baseline ─ T1-05 migration runner ─ T1-12
                         ├─ T1-02 backup + restore drill (first: it gates every production write) ─ T1-01 safe deploy + rollback ─ T1-03 server rebuild
                         └─ T1-09/10 settings, dependencies
TD-06a (small, P0)            T6-01..T6-09  (needs T1-06; T6-04 and T6-05 start with read-only checks)
TD-02  T2-01 parity test ─ T2-02 stale-job backstop (D-7) ─ T2-04 state ─ T2-05 nonprofit (D-5) ─ T2-06..T2-17
TD-08  T8-02..T8-14 alongside TD-02
TD-03  verified removal (T3-01..T3-12), each its own PR, needs T1-06
TD-04  consolidation (T4-01..T4-10), needs TD-03 for the same area
TD-05  splits, needs behaviour tests per file
TD-06b capacity, process split, guardrails (T6-10..T6-25, G1..G10); the process split is a gate before 10,000 jobs
TD-07  remaining documents last (T7-04..T7-06)
```

Gates: **T1-06 (the small test guard) and then T1-02 (backup and a proved restore) come first inside TD-01**; T1-02 gates every production write; the schema baseline and migration runner (T1-04, T1-05) gate every new column. The rows that need them name them in "Needs first".

## 4.2 Three parallel work chats (decided 14 December 2026, D-17; orchestration amended 16 December 2026; clarified 17 December 2026)

The ledger rule of 3 November 2026 allowed two code streams at once. The owner amended it, for the tech-debt period, to **three** file-area streams (table below), because those areas rarely touch the same files. **Amendment (16 December 2026):** owner approvals and sequencing run through **one control-room chat** (not three simultaneous owner chats). **Clarification (17 December 2026):** one **execution chat** runs the work and may use multiple agents inside that chat only; do not open other execution chats. The control room keeps the plan, the ledger and the starting prompts; file-area ownership in the table still maps which code a build may touch. Docs-only work from the control room does not count as a code stream.

| Chat | Owns (files) | Packages | First step |
|---|---|---|---|
| **1. Safety net and infrastructure** | `.github/`; `infra/` (deploy, server, backup, `infra/lightsail/Caddyfile`, systemd, PgBouncer, the migration runner and schema baseline); deploy and backup scripts in `scripts/`; CI and test configuration; runbooks in `docs/` | TD-01 (T1-01 to T1-12, **T1-02 first**), T6-11, T8-07, T8-08, T8-12, T8-13; the Caddy part of T6-04 | T1-06 (the test-list guard; small, and chats 2 and 3 want it), then T1-02 |
| **2. Public site** | `apps/frontend/**`; in the backend, `apps/backend/main.py`, `app/rate_limit.py`, `security/admin_auth.py`, and route-level error handling in `app/search.py` | T6-01, T6-02, T6-04 (code), T6-05, T6-06, T6-07, T6-08, T6-09, T6-23, T6-25 (usage alert), T8-01 to T8-06, T8-14; later the visible part of T2-09 (the Remote filter and badge, D-18) once chat 3's field exists | The caching fix T6-05 with T6-02; T8-01 as its own small pull request |
| **3. Data correctness** | `apps/backend/contracts/**`, `crawler_v2/**`, `crawler/**`, `orchestrator.py`, `app/landings.py`, `app/public_job.py`, `app/title_facts*`, `app/crawler_admin.py`, `app/job_management.py`, `app/sources.py`, `core/**`, `app/catalogue_rebuild.py`, `app/public_search_index.py`, `app/source_health.py`, `app/db_connect.py`; **new** migration files in `infra/migrations/` (chat 1 owns the runner) | TD-02 (T2-01 to T2-20; T2-09 is its backend part), T6-03, T8-09, T8-10; later T6-12 and T6-17 to T6-20 as assigned | T2-04 Done (PR1–PR3 #552–#555; production `--apply` 653 filled 17 Dec 2026). T2-05: Slice A–C Done (#558–#563; 58 EIN; FK held); Slice D + T2-13 in flight (EIN cohort + persist organisation_id). T2-01 step 2 done (#551). T2-02/D-7 and T2-20 complete (W-69 + W-72 + W-73; unread recovery same day) |

Not yet assigned (each is given to one chat when it starts, one at a time): TD-03, TD-04, TD-05, TD-06b (T6-10, T6-13 to T6-16, T6-21, T6-22, T6-24) and TD-07's remaining documents. TD-07 docs-only work can run at any quiet moment from the plan chat; it is not a code stream.

Afterwards, one at a time and each with its own approval: TD-03 (dead code), TD-04 (consolidation), TD-05 (splitting big files), TD-06b (capacity and the process split).

Rules that keep three chats safe:
- **One working copy, one branch and one pull request per chat**, started from the current `origin/main`. The ledger is the handover.
- **Production takes one merge at a time**, each with its own live check; the chats queue at the merge step. Each merge needs the owner's approval naming the head commit.
- **A file owned by another chat is not edited.** If a step needs one (for example T2-01 step 2, which touches `app/search.py`), it waits until the owner chat's pull request is merged, or the owner chat is asked to take it. T2-01 step 2 has since merged (PR #551). Where a package spans two chats it is split: T6-04 (code in chat 2, the Caddy line in chat 1, after the code merges) and T2-09 (field and detection in chat 3, the visible filter and badge in chat 2, after the field exists).
- **Items that reach into another chat's files are split or sequenced, never edited across.** T6-11 (deploy and readiness: chat 1 does the deploy side; the startup change in `main.py` is chat 2's, after chat 1's deploy change merges); T1-07 and T1-08 (CI configuration in chat 1; the type and test fixes inside `apps/frontend` in chat 2); T1-09 (the settings module is designed by chat 1; the `main.py` line is chat 2's); T2-20 **done** (W-69 backend, W-73 frontend; columns W-72); T2-09 still splits (field and detection vs visible filter/badge after the field exists, D-18); T8-14 (the public job fields and raw-HTML path in chat 3; `git_sha` and CORS in chat 2); T8-04 (the firewall part in chat 1).
- **Ledger edits:** each chat writes its own paragraph and rebases on `main` before merging, so ledger conflicts are resolved by the chat, not by the owner.
- **Further production DDL, backfills, and Gate 8** still need explicit approval and T1-02 where they write jobs data. **New** columns for T2-04 state, T2-09 modality, Gate 8, etc. still use the runner (T1-04/T1-05). D-7 DDL is applied (W-72).
- Read-only production access stays as in the ledger: only `aidjobs_readonly`, counts only, tunnel closed after use, no crawl, no reindex.
- The control room sequences approvals; file-area builds still queue at the merge step. The speed-up is limited by how fast approvals and live checks go.

## 4.3 Approvals and review rules (unchanged from AGENTS.md)

Each item needs your approval to investigate, to plan (which covers building, the review and its fixes) and to merge, naming the head commit. No crawl, database write or reindex unless you ask for that step. Orchestration, persistence and expiry changes (T2-02, T2-07, TD-05 on the crawler) get an independent review in an isolated clone. No refactor and new feature in the same PR.

## 4.4 How each package is proved (acceptance)

| Package | Proof |
|---|---|
| TD-01 | Rehearsed rollback; missed-backup email; timed restore; throwaway rebuild; CI builds DB from baseline; every test in a list or excused |
| TD-02 | Fixture per defect that fails before and passes after; read-only report of open nonprofit US jobs per state with the same number in API and admin; stale-job backstop shown on paused, partial, empty, returning cases |
| TD-03 | Each removal PR: import search, production-use check, green full run, tests and tables removed together |
| TD-04 | Golden-master comparison (same URLs, status codes, titles, canonicals, structured data, search results) before and after; no behaviour change |
| TD-05 | Same tests green; line counts and imports show the new shape; no behaviour change |
| TD-06 | The 3k/10k/25k synthetic benchmarks; guardrail tests in CI; alerts fire in a rehearsal |
| TD-07 | Docs checker green; every W-number resolves; the current-state page matches `/api/healthz` and the code |
| TD-08 | Each fix has a failing-then-passing test; header and CSP report-only results reviewed |

## 4.5 Acceptance for each P0 item

| Item | Done when |
|---|---|
| T1-01 | A deliberately broken deploy rolls back by itself in a rehearsal, and a deploy of a commit with failing CI is refused. |
| T1-02 | A missed backup sends an email; one restore into a scratch database is timed and written up; the written runbook was followed by someone else or by a fresh agent. |
| T1-03 | A throwaway server is rebuilt from the repository and serves `/api/healthz` with the right commit. |
| T1-04 | CI builds the database from the committed baseline, and the weekly drift diff against production is empty or explained. |
| T2-01 | One parity test runs the same fixtures through every copy of "open" and fails when any copy differs; counts before and after the single module are identical. |
| T2-02 | Tests show paused, partial, empty, returning and no-deadline jobs closing and reopening as D-7 says; the daily mail reports what was hidden. |
| T2-04 | Each US open job has a stored state with its basis; the per-state count is the same number in the API and the admin. |
| T2-05 | Open US jobs are counted only for organisations with a stored EIN / 501(c)(3) match; for the rest say nothing (no unverified / not-stated public or admin strip). |
| T6-01 | A simulated database failure gives a 503 (never a 404) and the website keeps the previous good page; a missing job gives 404 and a gone job still shows 404 (D-9). |
| T6-02 and T6-05 | After the change the live headers show HIT for job, state, country, org, hub, sector, role and function pages; a backend 500 during a rebuild leaves the previous page in place (checked with a mock backend). |
| T6-03 | A cold start answers 503 with Retry-After while the catalogue builds, and `/api/healthz` stays responsive. |
| T6-04 | The log shows distinct visitor addresses (or a shared-secret client header), and the website's own server traffic has its own limit. |
| T6-06 | The sitemap lists every open job above 5,000 (tested with 25,000 synthetic jobs), keeps the last good sitemap on a failure, and alerts on zero jobs. |
| T7-01 and T7-02 | Docs only: the docs checker in CI is green, every W-number still resolves, and the current-state page matches `/api/healthz` and the code. |
| T8-01 | A job with `</script>` in its title, organisation, location and description renders inert markup on the job and landing pages; the lint rule blocks a raw `JSON.stringify` into `dangerouslySetInnerHTML`. |

---

# PART 5. HOW THE US-FIRST STRATEGY MAPS ONTO THE PLAN

| Strategy need | What must be true | Where in the plan |
|---|---|---|
| 3,000 jobs from the top-10 states | A count that means "open, US, nonprofit by tax record, not UN, seen recently, one per real job" per state | T2-01, T2-02, T2-04, T2-05, D-3..D-5 |
| 10,000 | Sitemap, scheduler, catalogue passes, logs and connections scale; process split | T6-06, T6-10, T6-12, T6-17, T6-22 |
| 25,000 | Incremental model, separate worker, shared limits, memory ceiling | T6-10, T6-12, T6-21, G7 |
| 50 states in phases | `us_state` stored; per-state coverage metric; US own-site fixtures; bulk onboarding; landing pages for all states | T2-04, T6-18, T6-20 (landing pages and US SEO belong to the separate US SEO plan) |
| International and UN stay | Keep crawling; stop new onboarding; do not break sources that exist | D-6 |

---

# PART 6. NOT IN THIS PLAN, AND HOW EACH IS HANDLED

| Topic | Why not here | Proposed handling |
|---|---|---|
| US-focused SEO strategy (keywords, state and city landing content, internal linking, US-specific structured data, Search Console and Bing, backlinks) | It is marketing and content strategy, not code debt. The existing SEO was built international-first. | A separate US SEO plan (your decision whether and when). The SEO audit's engineering defects are already here: T6-06 (sitemap), T8-01 (structured data escaping), and the follow-ups below. |
| SEO engineering follow-ups the audit found (wrong location/employment-type values, stub descriptions, landing indexing threshold of 3, Google-ping queue) | They change what Google sees, so should be designed with the US SEO plan | Hand to the US SEO plan; SEO-03/04/05/06/10/12. Date rules shipped in T2-20 (W-69/W-72/W-73); the markup defect is fixed (W-59) |
| Visual design alignment (admin generation, contrast, sheets, shells, tokens) | Design, not technical debt | The UX plan (UX-19..21) and the design audit's P-list; only T4-10 and the accessibility basics appear here as engineering |
| Brand name fit and wording rules | Brand decision | D-15 |
| Employer features, email alerts, accounts | New features | Not in scope |

---

# PART 7. WHAT I STILL CANNOT SEE (read-only checks, no writes, no crawl, no reindex)

On the host or in consoles:
1. Real restart and startup timings; memory, disk, journald size; AWS alarm list; Lightsail burst credits.
2. The address the backend sees for visitors (Vercel's?); whether `OPENROUTER_API_KEY`, `MEILISEARCH_URL`, `INTERNAL_API_KEY`, `EXTRACTION_*` are set (`node scripts/env_check.mjs NAME`, never printed).
3. Firewall, SSH settings, `authorized_keys` count, sudo; permissions of `.env`/`.deploy-env`; leftover cutover files; Python version; crontab.
4. Response headers of `www` and `api` (HSTS, CSP, frame, nosniff).
5. Vercel: plan, usage, Node version, whether a 404 is cached for 600 s, why job/landing pages are uncached.
6. GitHub: collaborators, secrets, environment protection, Dependabot state.

In the database (aggregates only, `SHOW transaction_read_only = on` first):
7. Timezone; which identity hash form rows hold; whether the old public-read RLS policies exist; last-write and row counts for suspected dead tables and columns; count of live jobs whose text contains `</script`; open jobs per non-active source; number of duplicate groups across sources; whether production still matches the 27 October schema snapshot.

On a copy or locally (I ask first): restart and kill-mid-crawl; pool saturation; 3k/10k/25k synthetic capacity; golden-master snapshot of public pages and sitemap; the timed hosted restore drill (T1-02; a first restore into a disposable local database was done on 12 December). Cleanup at the end: drop only my own temporary databases and the pinned clone; leave no tunnel open.

Also owed: after 15:42 IST on 15 December, a live check that a gone job answers 404, not an error.

## Dated obligations

| Date | Item |
|---|---|
| 15 Dec 2026 (after 15:42 IST) | Live 404 check (above) |
| 20 Dec 2026 | Delete server's temporary backup copies; first scheduled weekly backup |
| About 10 Jan 2027 | Propose (not do) deleting the paused Supabase project after four weekly backups; needs your approval |
| January 2027 | First AWS invoice check |
| 1 Feb 2027 | Renew or end the accepted dev-tool advisories |
| Later | Remove the unused Vercel project (D-12 fallback); needs a separate owner approval. D-12 was decided 24 December 2026: Amplify Gen 3, Amplify Pro |
| 2 Oct 2027 | $116.53 of AWS credits expire; Python 3.11 end of life in October 2027 |
| 17 Jan 2028 | Paused Supabase can no longer be resumed |
| 31 Oct 2028 | $1,000 AWS Activate credit expires |

---

# PART 8. CONFLICTS BETWEEN THE AUDITS AND HOW I RESOLVED THEM

| Topic | Disagreement | Resolution |
|---|---|---|
| Number of "open job" copies | 7 vs ~15 vs "4+" | 7 distinct definitions; ~15 query copies. T2-01 starts with a test that finds them. |
| Untested test files | 15, 16, 17 or 18 files | The guard test (T1-06) produces the real list; counts differ by whether root `tests/` and `apps/backend/*.py` are counted. |
| `log_failure` bug priority | P0 (interfaces audit) vs P3 (security audit) | P1; trivial and bundled with T6-01. I verified the wrong arguments. |
| Single-process limit | P0 (cost audit) vs P1 (architecture) | P1 now with a hard gate before 10,000 jobs; at 3,000 it is not breaking. |
| Next.js advisories | "14 open" (docs audit, ledger) vs fixed (security audit) | Fixed on 23 November (PR #198). Ledger line is stale. |
| Rate limit | P0 vs P1 | P0 only after I confirm the address seen in the log; otherwise P1. |
| Landing error caching | Audit: cached 10 minutes. Live: landing pages are currently uncached | Both true at once: the code intends caching but live behaviour differs (T6-05). Confirm cause before relying on either. |
| Sizes | Audits count lines with different rules | I used my own script (2.1). |

---

# PART 9. EVIDENCE BASE

Thirteen independent read-only audits at commit `f8c68acc`: technical SEO; frontend and mobile; design and UX; tests, CI, deploy and operations; documentation; crawler architecture and scale; backend efficiency and resources; data model and US data quality; dead and duplicate code; system architecture and coupling; security and trust boundaries; failure modes and concurrency; interfaces, contracts and cost. Plus my own: AWS read-only re-baseline; monitoring and backup review; live cache-header checks on 10 URLs; Lighthouse runs (indicative only); a code-metrics script; and re-checks of the sitemap cap, the wrong `log_failure` arguments, the two public AI routes, the two untested files, the unsafe structured-data sinks, the Next.js advisory fix and the page cache settings.

The audits read code; they did not run it. Every **A** item is to be re-confirmed (and its regression risk tested) in the package that touches it, before any change.


---

# APPENDIX. DECISION AND EVIDENCE LOG, 14 AND 15 DECEMBER 2026

The owner's decisions and the evidence behind them, in the order they were taken (Addenda A to M). Where an addendum differs from the body above, **the body governs** (it was updated on 15 December 2026).

## Addendum A — Decisions recorded 14 December 2026 (user's words, in substance)

- **D-1 (strategy):** launch in the USA first, nonprofit focus. At least 3,000 jobs from the top 10 states + DC in phase 1, then 10,000, then 25,000 across all 50 states. International and UN jobs stay in the plan but are not the priority; later a separate tab. The 30 Oct growth plan is **on hold, not removed**; UK, Canada, Australia, Europe come eventually. Growth-plan decision 6 (marketing launch at ~2,000 jobs) is "not now". Beta launch when the first top-ten states reach 3,000 jobs. Work on both ATS boards and career pages. Brand "AidJobs" is final for now.
- **D-5 (nonprofit):** IRS 501(c)(3) public charities, foundations and humanitarian organisations, matched by EIN. Excluded: universities/schools, hospitals/health systems, 501(c)(6) trade associations, 501(c)(5) unions. **Edges confirmed 17 Dec 2026 (T2-05 plan):** museums / media / institutes **in** if 501(c)(3); universities / hospitals **out**. Labelling: verified match or say nothing (no unverified strip), including think tanks, civil society, and sector consultancies.
- **D-3 (count):** only open, US-located, verified 501(c)(3) jobs, UN agencies excluded, one count per canonical job. UN jobs kept apart under a UN category.
- **D-4 (states, ordered):** CA, DC, NY, IL, MA, then TX, PA, FL, WA, CO, MN. Next: VA, MD, then GA, NC, OH, MI, OR, AZ. Data check pending (see open points).
- **Homepage copy (not tech debt; separate approved step, US SEO plan):** title "Nonprofit Jobs & AI Hiring Platform | AidJobs"; meta description (154 chars); single H1 "Nonprofit Jobs & AI-Driven Hiring Platform" (also fixes the duplicate desktop/mobile H1); hero subheadline as given. Claim risk: "AI job descriptions" refers to an employer feature not yet built.
- Estimates taken as stated. Frontend-to-AWS: for information (see Addendum B).

## Addendum B — Investigation results 14 December 2026

**T6-05 (uncached pages) — cause CONFIRMED (V, reproduced locally).** Every route with a dynamic segment (`/jobs/[slugId]`, `/state/[slug]`, `/country/[slug]`, `/sector/[slug]`, `/role/[slug]`, `/org/[slug]`, `/function/[slug]`, `/hubs/[slug]`) is built as **ƒ Dynamic** by Next 16.4.6 even though each page sets `revalidate = 600`, because none exports `generateStaticParams` (no `dynamicParams`, `force-dynamic` or `no-store` anywhere). Live: `X-Matched-Path: /state/[slug]`, no `X-Nextjs-Prerender`, `Cache-Control: private, no-cache, no-store`, `X-Vercel-Cache: MISS` on repeated requests. Static pages (home, about, privacy, robots, sitemap) are cached. Local proof: `next build` shows ƒ for all `[slug]` routes; adding `export function generateStaticParams() { return []; }` to the state page turns it into ● (SSG/ISR) and `next start` serves `s-maxage=600` with MISS then HIT. The fetch `signal` is NOT the cause (read Next's patch-fetch source). Effect: every visit and every crawler hit renders on a Vercel function in iad1 (~800 ms from India vs ~300 ms cached); 25k job pages means 25k+ function renders per crawl pass.

**T6-02 (landing error caching) — CONFIRMED as a coupled hazard.** Today, errors are NOT cached (page is dynamic). The moment the cause above is fixed, a backend failure makes `LandingPage` return the "Temporarily unavailable" view with HTTP **200**, which ISR then caches for 10 minutes (and a failed background revalidation replaces a good cached page with a `noindex` page). Local proof: backend 500 gave 200, MISS, then HIT, HIT, with `Cache-Control: s-maxage=600, stale-while-revalidate=31535400`. So the two fixes must ship together: add `generateStaticParams`, and make the error result **throw** (in the page and in `generateMetadata`) so Next keeps the previous good page and never caches an error. Same review for job, org, hub pages. Priority P1; must be done before launch and before the sitemap grows.

**Frontend to AWS (information).** The live 13 Dec credit list includes AWS Amplify, Lambda, CloudFront, S3, App Runner, ECS (credits cover usage, not tax, Marketplace or domains). Recommendation: do not move now; fix caching on Vercel first; decide Vercel plan vs AWS at D-12 with measured traffic. Amplify's current Next 16 / ISR support not verified. **Superseded 24 December 2026:** production frontend is Amplify Gen 3 (D-12).

**D-4 data check (P0b ceiling, easy-board matches among finance-eligible orgs):** CA 63, NY 52, DC 28, MA 21, TX 12, FL 12, CO 12, PA 11, WA 10, IL 8, MN 8 = 237; others: VA 12, NJ 9, OH 5. Hospitals/universities still included in those counts. Needs fresh numbers.

## Addendum C — Further decisions recorded 14 December 2026 (evening)

- **Remote and abroad jobs:** agreed. Remote jobs from US nonprofits are counted separately; jobs located abroad are not in the US number (they go to the later international tab).
- **Health and education:** not included for now (D-5 stands). Ranking kept; to be checked against fresh counts of eligible organisations only. The user's view: thousands of eligible nonprofits per state, so supply should not be the limit; **keep searching until the 3,000 target is reached.**
- **EIN rule:** non-US humanitarian organisations without an EIN are treated as international, not US.
- **Beta gate:** 3,000 verified open US jobs across the top 10 states + DC. The "100 per state" figure is a goal, **not a rule** (strong states may cover weak ones).
- **ATS vs career pages:** pilot of about 20 organisations each way first. Expand as far as the target is met and credibility is not hurt. The user can supply lists of organisations.
- **Homepage copy:** the "AI job descriptions" claim stays, because the site will carry a tab where organisations can register interest in the feature, which is already being built. Condition recorded: the interest-registration tab must exist at or before the copy goes live (own approved step; the claim must not appear before the tab).

## Addendum D — D-7 and D-12 discussion, 14 December 2026 (evening, second part)

- **D-7 (decided and live, 16 December 2026; W-69 + W-72; unread refine 17 December 2026):** no-deadline jobs get a temporary working end date of 60 days from first seen; at that date the job is re-checked: gone from the employer's site means closed, still there means kept (reopened if it had closed). Existing rules already built (PR #145, contract section 6): a job missing from at least two complete counting runs (24 hours apart) expires, and returns if seen again. Also live: (a) source with no **successful read** for N=7 days: hide, reversible (ok/warn with jobs seen; not counting-crawl — that coupling over-hid boards on 16 December); (b) the shelf-life re-check above; (c) roster-like postings are detected by title and not counted in the 3,000. **Replaced on switch-on (decided 31 December 2026):** the per-job confirmation rule replaces the working end, the re-check and unread-source hiding; see the D-7 row in Part 1.
- **D-12 (user's direction):** stay on Vercel Hobby for now; decide Pro vs AWS after the employer side is built (target about 2 months, sponsored listings after that) and after the January AWS invoice. Hobby limits read from Vercel docs (updated 12 Nov 2026): 1,000,000 function invocations, 1,000,000 CDN requests, 100 GB data transfer, 10 GB origin transfer, 4 Active-CPU hours per month; exceeding them can pause the team for 30 days (no automatic resume); Hobby cannot connect to GitHub organisation repos (to verify how the project is connected); Pro charges on-demand ($0.60 per million invocations). Job count is not the limit; traffic and uncached rendering are. The T6-05 caching fix is a prerequisite. Add a usage alert. Sponsored listings and paid employer features require Pro (growth plan decision 12). **Replaced 24 December 2026:** see the D-12 row in Part 1.

## Addendum E — Read-only measurements and checks, 14 December 2026 (evening)

**Vercel (dashboard read-only, team aidjobs-projects, Hobby, last 30 days to 14 Dec 07:30):** Fluid Active CPU 2h 1m of 4h (50%); Fast Origin Transfer 5.54 GB of 10 GB (55%); ISR Reads 483K of 1M; ISR Writes 94K of 200K; CDN Requests 120K of 1M; Function Invocations 106K of 1M; Fast Data Transfer 2.57 GB of 100 GB. The project `aid-jobs-frontend` is connected to `AidJobs/AidJobs`. GitHub owner `AidJobs` is a **User account, not an organisation**, so the Hobby Git restriction does not apply. Before any real traffic, Active CPU and Origin Transfer are already half used: pre-launch crawler/monitor/preview load plus uncached rendering (T6-05). Hobby usage windows roll over 30 days; going over can pause the team (no auto-resume).

**D-7 measurements (production, `aidjobs_readonly`, `transaction_read_only=on`, counts only, tunnel closed afterwards):** jobs: 2,364 active, 2,283 closed (closes began 15 Nov 2026); sources: 140 active, 2 deleted, 1 paused. Open (approximate rule): 2,285 all; **757 US-located (country_iso US), of which about 82 are United Nations and 333 carry the remote flag**; 614 US open jobs have no deadline (81%); 1,403 of all open have no deadline. All 757 US open jobs were last seen within 14 days (747 within 3 days); 665 sources ok, 88 warn, 4 failed; no active no-deadline US job is older than 30 days (the database only has about a month of closing history). US open jobs come from 84 organisations; top two (United Nations 82, People Assisting the Homeless 59) are 19%; 46 orgs have 1-4 jobs. Closed US jobs: 193. Median life of closed no-deadline US jobs 5 days (p90 9) is censored by the short history and must not set N. Roster-like titles (approximate regex): 6 open US, 44 all. Closed-by-deadline jobs still listed by employers: 267 (all past deadline; no flapping seen). `sources.last_success_at` is empty for all 140 sources (dead column; health must use crawl logs).

## Addendum F — Remote vs hybrid and the JobPosting schema, 14 December 2026 (late evening)

- **Decision:** remote US nonprofit jobs count toward the 3,000 (user). Only genuinely remote jobs are "remote"; hybrid jobs count as located jobs (their city/state).
- **Verified:** `jobs.is_remote` is by design one bucket "remote OR hybrid OR home-based" (`contracts/remote_modality.py`; search filter `work_modality = 'remote' OR 'hybrid'`). The live JobPosting builder (`apps/frontend/lib/site/jobPostingJsonLd.ts`, already in the repo) sets `jobLocationType: TELECOMMUTE` whenever that flag is true. Google (read 14 Dec 2026): TELECOMMUTE only for jobs that are 100% remote; do not mark up occasional or negotiable remote work. So hybrid jobs are marked up wrongly today. Policy risk: structured-data violations can lead to a manual action.
- **Measured (production read-only, open US jobs, 757):** flag true 333, null 335, false 89. Detector on title+location+description for the 333: remote only 96, home-based+remote 6, hybrid+remote 124, hybrid only 68, home-based+hybrid 18, home-based only 2, none 19. Title+location only: remote 68, hybrid 6, none 259 (flag came from the description only). Confident fully-remote about 68 to 102; hybrid-only about 92 or more; the rest ambiguous. `work_modality` is empty on every open job; `region_code` is empty on all 757 US open jobs; `city` filled 476/757; `posted_on` present on 683/757; `compensation_visible` true on 0.
- **Pasted code review (from an AI chat, not adopted as drop-in):** same `is_remote` test, so it does not fix hybrid; relies on `region_code` (empty) and compensation fields (not in the public payload, none visible); defaults salary unit to YEAR; builds its own URL with host `aidjobs.co` instead of the canonical `www` and `jobPath`; adds invented `<h3>` headings to descriptions; duplicates an existing builder. Worth keeping: word-boundary meta description helper; `addressRegion` and the state breadcrumb once US state data exists.
- **Plan item (new, own approved step, contract decision):** a separate work arrangement field (remote / hybrid / on-site / unknown) with stricter detection; JSON-LD TELECOMMUTE only for confirmed fully remote; hybrid with physical `jobLocation`; US state field (T2-04).

## Addendum G — Pay and remote experiments, 14 December 2026 (late evening, second part)

- **Decisions:** the site's Remote filter and badge show only fully remote jobs; hybrid is a separate label (user, yes). The Google-markup fix (no TELECOMMUTE for hybrid) is a small, separate, urgent pull request before the full plan (user, yes).
- **Pay in the text of open US jobs (757, production read-only):** description over 200 characters 683; any dollar amount 417; a salary-range pattern 302 (40% of all, 44% of those with a description); pay words 439. `compensation_*` columns are empty. Pay-transparency laws (searched 14 Dec 2026, several 2026 legal summaries; not legal advice): salary range required in postings in CA, CO, CT, DC, HI, IL, ME, MD, MA, MN, NJ, NY, VT, VA, WA (employer-size thresholds apply, e.g. MA 25+ in MA, MN 30+, WA/CA/IL 15+, NY 4+, CO and MD all). Eight of the eleven phase-1 jurisdictions are covered (CA, DC, NY, IL, MA, WA, CO, MN); TX, PA, FL are not. Google's guide: `baseSalary` is the actual base salary as provided by the employer (not an estimate); everything in markup must be visible on the page. So: show pay on the page, extract it only from the employer's posting (ATS pay fields first, then strict text rules), emit `baseSalary` only for explicit figures.
- **Remote detector experiment (28 manual reads, indicative only):** "remote" group 10: 8 truly remote (location said Remote or text said fully remote), 2 wrong (a benefits line "remote-work costs"; a hybrid role with 8 office days a month); one of the eight is a roster whose Africa location is stored as US. "Hybrid and remote" group 10: 0 fully remote; 6 on-site (the detector missed negations such as "does not offer fully remote positions" and "does not involve remote or hybrid work"), 3 hybrid, 1 optional. "Hybrid" group 8: 6 to 7 correct. Lesson: a Remote word in the title or location field is reliable; description-only flags are not; negation and benefits handling are weak. The earlier flagged-remote figure of 333 overstates remote jobs.
- **Next experiment (own step):** label about 200 US jobs by hand and score the detector (and a stricter rule: title/location Remote, or explicit "fully/100% remote" with no negation or in-office words) before choosing the rule.

## Addendum H — Live markup investigation for the urgent JobPosting fix, 14 December 2026 (night)

Sampled 150 live job pages (random, from the sitemap, 2,339 job URLs): 126 carry JobPosting (24 do not, by design: no employer posting date). **44 of 126 (35%) carry `jobLocationType: TELECOMMUTE`.** Of the first 20 inspected, about 14 are not fully remote on the evidence (e.g. a maintenance technician, school tutors, a "Hybrid within Washington D.C. Metro area" role, country consultants), about 6 look genuinely remote (Mozilla "Remote US/Germany/Sweden", Recidiviz, GiveDirectly, Enveritas). Also found: for confirmed-remote jobs without a country the builder adds a second `jobLocation` whose `addressCountry` is the invalid value `ZZ` (3 of 20); and location strings that are not places (`Hybrid within...`, `Global - Remote Work`, `: Malaysia`) are used as `addressLocality`. Plan: own PR (ledger W-59, next free number), markup only; see chat for the plan text.

## Addendum I — Country gap and markup rules, 14 December 2026 (night, second part)

User's views: US jobs should carry US; fall back to US if the job is from a US nonprofit; a city, state or province implies US; give no-deadline jobs our own deadline (60 days from posting date); show a posting date. Agent's evidence and answer: 302 of 2,285 open jobs have no `country_iso`; 66 of them look US ("San Ramon, CA", "San Leandro, CA", "Remote (in the U.S.)" x9, "Orange County"), but others are not US or not places ("Noida, South Asia, IN" = India, "SANTIAGO", "California Academy of Sciences", "Region of the Americas", "2 Locations"); two-letter state codes clash with country codes (CA, IN, DE, ID). Therefore: country comes from the location reader (a data step, backfill with its own approval), never guessed in markup; an organisation-country default is not "clearly stated" for Google and US nonprofits hire abroad (the Prosper Global roster is stored as US while located in Eastern Africa). Markup: omit JobPosting whenever `country_iso` is missing (Google requires `addressCountry`). validThrough for no-deadline jobs and datePosted when the employer's date is missing: recorded as the user's direction, to be built with D-7 (single rule; anchor on first seen or last confirmed, not on an old employer posting date; show the date on the page because Google requires markup to be visible). Pay-transparency and fully-remote rules as in Addenda F and G. **Replaced 30–31 December 2026:** no-deadline jobs get no deadline of our own and no `validThrough` (`job-freshness-decisions-2026-12-30.md`, decision 4; D-7 row in Part 1).

## Addendum J — Missing country: decision D-16 (14 December 2026, 23:09 IST)

**Decision (user: "Do as you recommend"):** a job with no `country_iso` but a clear US place is fixed at the source, not guessed in the markup.

1. **Where.** The location reader in the backend (`country_iso` for every job). The markup file (`jobPostingJsonLd.ts`) keeps its rule: no country, no markup. PR #524 is not changed for this.
2. **Rule (strict).** Set US only when the text matches one of: "City, ST" with ST a US state or DC code and no other country named; "Remote (in the U.S.)" or "United States" written in the text; a US state spelled out ("Austin, Texas"). Ambiguous places stay without a country ("CA" California or Canada, "IN" Indiana or India, "Santiago", "Birmingham", "Georgia", "Paris, TX" without context). The employer is never used to decide (World Relief and Winrock post jobs abroad).
3. **Backfill.** A separate step with its own approval, because it writes to the jobs database. Order: reader fix with tests (new crawls), then a hand check of the about 66 open jobs that look US, then the list shown to the user, then the write.
4. **Effect on numbers.** The 66 are not in the 757 US-located open jobs; the true US count is about 823. The remaining about 236 of the 302 open jobs without a country need a human check or a better source (not guessed).
5. **Meanwhile.** Those jobs keep their pages and indexing; only the JobPosting rich result is missing.
6. **Where it sits in the plan.** TD-02 (data quality), together with the US state field (T2-04). A frontend guess in the markup was offered as an alternative and not chosen.

## Addendum K — PR #524 merged and checked live (14 December 2026, 23:11 IST onward)

- **Merged:** PR #524 (W-59), squash commit `fff2a02743e318842aac805d2957e35133297a53`, at the approved head `32b5bdc7`. Production deployment status: success. Main folder fast-forwarded; remote branch deleted; scratch clone removed.
- **Live resample (same 150 pages, seed 11):** JobPosting on 111 pages (was 126; the 15 missing are jobs without a country). TELECOMMUTE on 13 (was 44, from 35% of marked pages to 12%). Pages containing the country ZZ: 0 (was 3 of 20 remote pages). Every TELECOMMUTE page has `applicantLocationRequirements` and no `jobLocation`.
- **Read by hand, 13 TELECOMMUTE pages:** 12 are clearly remote (10 Mozilla roles with "Remote <country>" and the employer's remote tag; Evidence Action, "fully remote candidates"; UNICEF Innovation Manager, "(Fully Remote)" in the title). 1 is borderline: UNICEF Project Manager, "Istanbul, Türkiye or Remote" (the employer offers a choice).
- **Follow-up (small, not yet approved):** treat "or Remote" and "Remote or" in the title or place as not confirmed fully remote. Add it to the next markup change, together with the visible filter and badge step; it is not urgent.
- **Ledger:** W-59 was written before the merge. Its merge record (commit, live result) goes into the next docs PR (the plan PR, W-58), not a separate PR.

## Addendum L — Parallel chats and the remaining recommendations (user, 14 December 2026, 23:50 IST)

- **Streams amended (14 December 2026):** up to **three** file-area streams may change code during the tech-debt period (amends the ledger rule of 3 November 2026, "at most two streams"). Split: area 1 safety net and infrastructure (TD-01); area 2 frontend, caching and security (T6-01..T6-09, T8-01/02); area 3 data correctness (TD-02, TD-08 backend). TD-03, TD-04, TD-05 follow one at a time. Area 3 does not write to the jobs database until area 1 has proved backup and restore (T1-02). **Orchestration amendment (16 December 2026):** one control-room chat owns sequencing, ledger updates and starting prompts (replaces three separate owner chats for TD). Each build still has its own branch and working copy; production still takes one merge at a time with its own live check. (The exact split and file ownership are in section 4.2, which governs.)
- **Decisions accepted as recommended:** D-2, D-6, D-9, D-10, D-11, D-13, D-14, D-15 (section 1.4 as written; D-9 also as already decided: 404 stays, a true 410 is deferred; D-10: do not decide yet, fix caching and measure first; D-11: turn on server snapshots). D-8 was decided afterwards (Addendum M and section 1.4).

## Addendum M — D-8 measurement: identity of a job (read-only, 15 December 2026, 00:00 IST)

Method: counts only, read-only login, tunnel closed after. Open jobs 2,298 (755 in the US). Today a job's identity is the hash of title plus normalised apply URL (contract section 8; two historical algorithms kept; no new algorithm without a separate approved decision). `duplicate_of` exists but is empty on all rows.

- Open jobs with the same organisation, title and location but a different URL: **24 groups, 29 extra rows (1.3%)**, all inside one source, none across sources; 12 extra rows among the 755 US jobs (8 groups). United Nations 18 of the 29.
- Same apply URL on two open rows (different titles): 2 groups, 2 extra rows.
- Closed rows whose URL is now on an open row (job re-keyed after a title edit): 33.
- Same organisation and title but different places: 111 groups, 230 extra rows. This is normal (one posting per country or city, for example Mozilla); not duplicates.
- 1,799 of 2,298 open URLs (78%) already carry a long number, an id or a code, so the employer's own id is mostly inside the key already.
- `canonical_hash`: 2,298 distinct on 2,298 open rows, none empty.

**Recommendation for D-8:** keep the identity as it is (no second key, no new algorithm): the measured duplicate rate is 1.3% and re-keying 33 jobs. Then three small safeguards in TD-02: (1) the count for the 3,000 gate drops same organisation, title, location duplicates inside a source (D-3: one count per real job); (2) a duplicate-rate measure per source in the daily mail, with an alert above 3%; (3) when a second source is added for an organisation that already has one (an ATS board and its career page), the add-source flow warns and the count removes cross-source duplicates; today there are none, but crawling both ways for the same employer (D-1) will create them. Revisit a second key (the employer's id) if the rate passes 3% or cross-source duplicates appear.
