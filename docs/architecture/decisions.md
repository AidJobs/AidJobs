# AidJobs — decisions index (D-1..D-18)

**Purpose:** Short pointers to durable product/ops decisions. Authoritative wording and evidence live in `technical-debt-plan.md` (Part 1 decision table) and, where amended, `aidjobs-migration-contract.md`. Do not duplicate essay-length history here.

**Last indexed:** 30 December 2026 (D-7 repair merged; C-8 crawl cadence, amended that evening; job freshness decisions).

| ID | Title | One-line summary | Where recorded |
| --- | --- | --- | --- |
| D-1 | Strategy | USA nonprofit first; growth plan §7 order **on hold**; beta when top-ten states reach ~3,000 open. | TD plan; AGENTS current order |
| D-2 | Meaning of 3k / 10k / 25k | Marketing-launch **gates**; site stays live; “≥100 per state” is a goal. | TD plan |
| D-3 | Open US nonprofit job | Open, US-located, verified 501(c)(3), UN out, seen recently, one count per real job; fully remote US counts. | TD plan |
| D-4 | Phase-1 states | CA, DC, NY, IL, MA, TX, PA, FL, WA, CO, MN (then VA, MD, …). | TD plan |
| D-5 | “Nonprofit” | IRS 501(c)(3) via stored EIN; not universities/hospitals/trade associations/unions in phase 1. | TD plan; Gate 8 / T2-05 |
| D-6 | International sources | Keep existing crawls; stop new international onboard. | TD plan |
| D-7 | No-deadline / unread sources | Working end **60 days** from first seen; hide unread source after **N=7** days (successful-read refine 17 Dec). Implemented W-69 / W-72 / recovery. 30 December 2026: in the re-check classifier an employer HTTP 410 and a final URL path of `/vacancies/vacancy-not-found.aspx` are `hard_404` (merged in #653 `d221f7f5`). **Evening of 30 December 2026:** the owner decided that one per-job rule replaces the unread-source hiding and the 60-day re-check; these rules stay in force until it is switched on. | TD plan; contract; `job-freshness-decisions-2026-12-30.md` |
| D-8 | Job identity | Keep title + cleaned apply link; add count/de-dupe safeguards; revisit employer id if dupes >3%. | TD plan |
| D-9 | 404 vs 410 | Keep **404**; true 410 deferred. Unchanged by the 30 December 2026 D-7 decision on employer 410 responses. | TD plan |
| D-10 | Server/DB location | Not decided yet — measure from US after caching work. | TD plan |
| D-11 | Lightsail snapshots | **On** (keep 7). | TD plan; ledger |
| D-12 | Frontend host | Production frontend is Amplify Gen 3 `aidjobs-frontend` (us-east-1), Amplify Pro (USD 20 a month, overage off). Canonical `https://www.aidjobs.co`; apex 308 to www. Vercel Git disconnected; Vercel project kept until the owner decides to remove it. Git auto-deploy failed for #605–#608; restored 26 December 2026 by #609 (both `aidjobs-frontend` and spare `aidjobs-frontend-2`); cause unproved. 21 December goal: notes-only and backend-only merges should not rebuild the website; Amplify Gen 3 does not currently skip those merges by path. Replaced 24 December 2026. | TD plan |
| D-13 | Two protected files | Left untouched; not decided. | TD plan |
| D-14 | Docs-only CI lane | Optional; unused unless owner asks. | TD plan |
| D-15 | Brand name | “AidJobs” final for now. | TD plan; brand-positioning |
| D-16 | Missing country | Strict location reader only; no employer-inferred country; backfill separate. | TD plan |
| D-17 | Parallel work | One control-room chat + one execution chat (multi-agent inside execution OK); production one merge at a time. | TD plan; ledger Now |
| D-18 | Remote on the site | Remote filter/badge = fully remote only; hybrid separate (after T2-09 labelled test). | TD plan |

## Other recorded decisions

| Date | Decision | Where recorded |
| --- | --- | --- |
| 30 December 2026 | **Crawl cadence by new jobs (C-8).** The owner decided that C-8 replaces the adaptive rules of decision 13 (W-39). The interval is the time expected for one new job, measured from `crawl_logs.inserted` over 14 days of ok and warn listing crawls without the source's first crawl. Minimum 6 hours; maximum 3 days with open jobs and 14 days with none. Org-type default under 3 days of history; a custom `crawl_frequency_days` stays the interval. **Amended that evening:** every source with jobs is crawled at least every 3 days; a custom interval is capped at 3 days while the source has jobs; jobs hidden by D-7 count as jobs; the 29 active custom 7-day sources move to Auto (the write is prepared, not run, and needs its own approval). Built in #659, not yet merged. | `growth-and-seo-plan.md` decision 13; `td-closeout-plan-2026-12-26.md` C-8; `job-freshness-decisions-2026-12-30.md` decision 1; ledger |
| 30 December 2026 (evening) | **Job freshness.** Five owner decisions: scheduling at least every 3 days (row above); one per-job rule replacing D-7's unread-source hiding and 60-day re-check (check after 7 days unconfirmed, hide after 14, expire after 30; contract section 6 amendment with its own approval; target live before 27 January 2027); no removal of undated jobs for age alone, newest first in Recommended with roster-like titles below; no "Open until" date or `validThrough` for undated jobs (built in #662, not yet merged); look for the three iCIMS sources' current careers addresses now (found: none has moved; iCIMS is offline). | `job-freshness-decisions-2026-12-30.md` |

Settled “Decisions waiting” rows that are done should stay pointed here; still-open owner choices stay in the active ledger Now / open-work tables (after T7-01b).
)