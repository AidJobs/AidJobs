# Job freshness decisions (30 December 2026, evening)

**Status:** Five decisions made by the owner on the evening of 30 December 2026. Recorded by DOC-3, a docs-only pull request. This record changes no code and no production data. Each build and merge still needs its own approval; the order of work is in `td-closeout-plan-2026-12-26.md`, section 6. **Update, 31 December 2026:** five further owner decisions and the results of that night are under "Owner decisions of 31 December 2026" below.

**Contract:** DOC-3 did not edit `aidjobs-migration-contract.md`. The amendment was approved separately on 31 December 2026 (see below); it adds the per-job rule to section 6 and the search order to sections 2 and 6, and corrects the wrong Workday example in section 9. Today's D-7 rules stay in force until the per-job rule (decision 2) is switched on.

**Background:** D-7 is recorded in `technical-debt-plan.md` (Part 1 and Addendum D) and in contract section 6. The morning's C-8 decision is in `decisions.md` and `td-closeout-plan-2026-12-26.md`.

## 1. Scheduling

- Every source with jobs is crawled at least every 3 days.
- A custom `crawl_frequency_days` is capped at 3 days while the source has jobs. This amends the morning's decision that "a custom interval stays the interval".
- Jobs hidden by D-7 count as jobs for scheduling.
- The 29 active sources with a custom 7 days, all added on 6–7 December with no recorded reason, move to Auto. The write itself needed its own approval, given on 31 December 2026; it has run (see the appendix).
- Built in C-8 #659, merged 31 December 2026 as `cabbd4f1`. The preview is under the findings below; the Auto switch is in the appendix.

## 2. One per-job rule

One per-job rule replaces D-7's unread-source hiding and its 60-day working-end re-check. Deadline expiry and absence expiry stay unchanged.

- **a. Which jobs.** Any open job, with or without a deadline, that has not been confirmed for 7 days gets its own page checked, whatever the cause (unreadable source, empty listing, partial listing, half-match lock).
- **b. Outcomes.**
  - Confirmed open: the job stays visible and is checked again in 7 days.
  - Confirmed closed: the job expires.
  - Can't tell: the job stays visible and is retried daily, and is hidden 14 days after it was last confirmed.
- **c. Hidden and expired jobs.** Hidden jobs are checked weekly and return when confirmed open. After 30 days without confirmation they expire. Any job expired by this rule returns when a later crawl sees it, unless its deadline has passed.
- **d. Restoring.** A successful crawl restores only the jobs it saw. Admin suppression is never touched.
- **e. Evidence.** "Open" needs evidence of that job on the page, such as its title. Hiring systems with generic page shells need a system-specific check. A system that cannot be read reliably counts as can't tell.
- **f. Limits.** There is a daily cap on checks, and a brake that stops removals and alerts the owner when an unusually large number would go in one day.
- **g. Daily mail.** The daily mail puts a source at the top, with the number of jobs at risk, when it has not been read for 3 days. Otherwise it carries totals (checked, kept, removed, hidden) and source-level problems only. There are no per-job lists for manual review.
- **h. Starting values.** 7, 14 and 30 days are starting values and may be adjusted after the trial. (31 December 2026: they stay; a later change is a new amendment.)
- **i. Order.** Trial, then a contract section 6 amendment approved separately, then build, one week report-only, then switch on. Target: live before 27 January 2027. Today's D-7 rules stay in force until then. This takes up the parked apply-link schedule and soft-404 expiry items for unconfirmed jobs only. (31 December 2026: the amendment and the build plan are approved, with the additions in section 7.1 of `per-job-check-trial-2026-12-30.md`; the revised dates are below.)

## 3. Jobs without a deadline: age and order

- Jobs without a deadline are never removed for age alone.
- In the Recommended order they are sorted newest first, and roster-like titles (`contracts/roster.py`) go below real vacancies.
- Mixing dated and undated jobs is a separate later proposal.
- 31 December 2026: the contract text for this order is approved and applied in contract sections 2 and 6. The order is not yet built; it may be built during the report-only week (`public-ux-direction.md`, "Order and urgency").

## 4. Jobs without a deadline: shown end date

- Jobs without a deadline no longer show an "Open until" date and send no `validThrough` to Google.
- This replaces the owner's 14 December direction to give them AidJobs' own deadline (`technical-debt-plan.md`, Addendum I).
- Posting and first-seen dates stay.
- Built in #662 (`15dc018f`, frontend only), merged 31 December 2026; see the findings below.

## 5. iCIMS sources

The owner decided to look for the current careers addresses of the three iCIMS sources now, without waiting for the January retries. (The three sources recorded in `debt-register.md` are Church World Service, SOS Children's Villages and NRDC.)

The investigation found that none of them has moved; see the findings below.

## Owner decisions of 31 December 2026

Numbered 1 to 5 for that day, separately from the five decisions above. "The plan" is `per-job-check-trial-2026-12-30.md` as it stood at `f9007bad`.

1. **P-1:** keep the 2 GB server. Before the catalogue reaches 10,000 jobs, make the remaining whole-catalogue steps of the pass incremental and confirm with the harness. The R-3 backfill moves to that same step. Neither is built now.
2. **Per-job rule:** the recommendations in section 7.1 and all six in section 10 of `per-job-check-trial-2026-12-30.md` are accepted, including that jobs on refusing or tightly capped hosts count as can't tell from the third such day. 7, 14 and 30 days stay. The UN Careers and BambooHR exploratory endpoints are not used.
3. **Schedule:** build now. Target the migration and the start of the report-only week by 4 January 2027 and switch-on about 13 January 2027. The 15 January checkpoint and keeping D-7 if switch-on slips stay.
4. **iCIMS:** keep the three sources unchanged and let the automatic retries run. The standing daily recovery approval is declined. From 6 January 2027 each execution run checks their DNS read-only; if iCIMS is back and a source is still paused, the control room proposes recovery. Validating an iCIMS check follows its return. This no longer blocks later work.
5. **Order:** the search order, lasting pause and city flip may be built during the report-only week, after the per-job build PRs have merged. Lane F onward is unchanged.

**Contract amendment.** The owner's approval of 31 December 2026 is the separate written decision under contract section 6. It applies sections 7.2–7.4 of the plan word for word and the two search-order edits of its section 9, with the decision date 31 December 2026, and removes Church World Service from the Workday example in contract section 9. The related records named in section 7.5 of the plan and `public-ux-direction.md` are updated with it.

**Build.** The build plan in section 8 of the plan is approved separately, with the changes listed there under "Approved changes": five stacked PRs, each merge with its own approval, and the promote with production approval after a backup. The report-only week starts with the promote. Switch-on needs its own approval.

**Order.** The revised order is in `td-closeout-plan-2026-12-26.md`, section 6 ("Order of 31 December 2026"). Calendar entries are in `debt-register.md`.

**Done that night** (owner approval of 31 December 2026): C-8 #659 merged as `cabbd4f1` at 02:18:34 IST (30 December 20:48:34 UTC); the Auto switch ran; #662 merged as `ce69d7f0` and #663 as `d59d4322`. Results: ledger section "31 December 2026 (night)". C-8's step 5 check is left for after 4 January 2027.

## Context from the 30 December daily mail

- ICARDA has been half-matched since 25 December.
- 60 hidden jobs: NRDC 25, Church World Service 23, SOS 4, Common Future 2, and one each at Luminate, News Revenue Hub, Greenbelt Alliance, Global Energy Monitor, Global Fund for Women and C4ADS.
- The mail's still-hidden count includes rows later expired by deadline. This is true in code (`DAY_COUNTS_SQL` in `contracts/d7.py` has no status filter); 0 rows were affected on 30 December, and the first will be an SOS job with a deadline of 2 January, from the 3 January pass. The fix is in build PR 4 of the per-job rule (31 December 2026).

## Findings of 30 December 2026 (evening)

The findings are kept as recorded that evening. Status lines and recommendation labels were updated on 31 December 2026.

### C-8 preview and prepared Auto switch (decision 1)

C-8 #659, final head `85fe3f10`; independent review of `fad7b377` PASS WITH NITS, all eight nits fixed; CI green (5,165 backend and 288 PostgreSQL tests, frontend green). It was rebased onto `72ca124c` (C-7).

- A source has jobs when it has an open job, or a job hidden only by D-7 that would otherwise be open (`OPEN_OR_UNREAD_SUPPRESSED_SQL` in `contracts/d7.py`). Admin-suppressed jobs and hidden jobs that are expired or past their deadline do not count.
- For a custom source with jobs, or when the cadence inputs cannot be read, the interval is capped at 3 days after backoff and jitter. A custom source without jobs keeps its interval. Finishing a run, lock takeover and recovery all pass through the same code.

Read-only preview from production, 30 December 2026 at 15:17 UTC, for the 137 active sources:

| | Crawls a day | Change |
| --- | --- | --- |
| Now, from each source's stored interval (`next_run_at - last_crawled_at`) | 79.5 | |
| Now, actual listing crawls over the last 7 days | 91.0 | |
| C-8 with the cap and D-7 hidden jobs counted | 66.8 | -15.9% |
| The same, with the 29 custom 7-day sources on Auto | 67.4 | -15.2% |
| For comparison: the morning's rules on the same data | 60.2 | -24.2% |

| Group | Sources | Now | With cap | With cap and Auto switch |
| --- | --- | --- | --- | --- |
| Automatic | 107 | 69.6 | 56.4 | 56.4 |
| Custom | 30 | 9.8 | 10.5 | 11.1 |
| Of which the custom 7-day sources | 29 | 9.5 | 9.5 | 10.1 |

125 sources have jobs. Seven of them have only D-7 hidden jobs (8 jobs): C4ADS, Common Future, Global Energy Monitor, Global Fund for Women, Greenbelt Alliance, Luminate Foundation and News Revenue Hub. With the cap, 4 automatic sources sit at 6 hours, 66 at 3 days and 11 at 14 days, and 28 custom sources are capped at 3 days. With the Auto switch, 91 sit at 3 days and 12 at 14 days, and Kiva (1 day) is the only custom source left. No source had under 3 days of history.

| Source | Now | C-8 | Jobs | New jobs in 14 days |
| --- | --- | --- | --- | --- |
| United Nations | 33.0 h | 6.0 h | 427 | 408 |
| UNICEF | 10.6 h | 6.0 h | 200 | 216 |
| Plan International | 12.6 h | 6.0 h | 32 | 61 |
| Nature Conservancy | 5.2 h | 12.4 h | 83 | 27 |
| People Assisting the Homeless | 85.8 h | 13.4 h | 76 | 25 |
| Human Appeal | 11.6 h | 48.0 h | 42 | 7 |
| EBRD | 11.0 h | 48.0 h | 19 | 7 |
| Street Child | 11.5 h | 67.2 h | 17 | 5 |
| ICRC | 12.7 h | 72.0 h | 13 | 1 |
| ICARDA | 11.1 h | 72.0 h | 3 | 1 |
| Common Future | 118.9 h | 72.0 h | 2 hidden | 0 |
| News Revenue Hub (custom 7 days) | 178.8 h | 72.0 h | 1 hidden | 0 |

**Auto switch.** Prepared 30 December; approved and run on 31 December 2026. One guarded UPDATE as role `aidjobs_app` sets `crawl_frequency_days` from 7 to 3 on the 29 sources. `sources` has no user triggers, and no non-active source is at 7 days. The list, the SQL and the undo are in the appendix.

**Stored `next_run_at` is left alone.** Each source takes the new interval when its next run finishes. At 15:34 UTC, 89 of the 125 sources with jobs had `next_run_at` more than 3 days after their last crawl; the latest is 4 January 2027, 05:54 UTC. For sources with open jobs the longest stored wait is 5.05 days, inside D-7's 7-day rule. The two longest waits (News Revenue Hub 7.45 days, C4ADS 6.61 days) are on sources whose only job is already hidden. Pulling them in would be a second production write and would make 13 sources due at once.

**Limits.** Paused sources still wait for the weekly retry. A capped 7-day custom source lands at exactly 3 days. The mail's overdue threshold still uses the org-type default or the uncapped custom value, counted from `next_run_at`. When the per-job rule replaces D-7's unread hiding, `OPEN_OR_UNREAD_SUPPRESSED_SQL` has to count the jobs that rule hides. (The approved build keeps the D-7 marker for those jobs, so they are counted.)

### Trial of the per-job rule (decisions 2 and 3)

Investigation only, code at `72ca124c`, database snapshot 15:16 UTC. 255 of 400 allowed GET requests through `contracts.outbound`, 15:24–15:40 UTC, 31 hosts, 188 items. No database writes. The per-system tables, every wrong answer, the contract amendment and the full build plan (both approved 31 December 2026) are in `per-job-check-trial-2026-12-30.md`. An independent review failed the first draft; the revised plan passed re-review and its eight smaller points were applied.

**State.** 2,383 open jobs (1,468 without a deadline) in 118 sources; 37 unseen over 7 days, 20 over 14; 60 hidden by D-7 (52 iCIMS).

**Method.** Up to 5 known-open and 5 recently absence-closed jobs for each of 18 hiring systems, plus every long-unseen job and every hidden job outside iCIMS.

| Classifier (open / closed / can't tell) | Known-open (84) | Known-closed (51) |
| --- | --- | --- |
| Generic, frozen before fetching | 78 / 0 / 6 | 7 / 37 / 7 |
| With rules fitted on the same sample | 78 / 0 / 6 | 1 / 48 / 2 |

- Today's probe called 32 of the 51 closed jobs "ok". Closed notices sat 23,000–42,000 characters into the page.
- Added rules: Cornerstone requisition status, Workday `postingAvailable`, Lever `noindex` as can't tell, and superseded duplicate rows.
- The remaining disagreement is one Cornerstone job still marked open in its API but absent from 12 complete crawls.
- No false closure of a known-open job. Refusals stopped WRI (Workday), UNICEF and World Vision Australia.
- UN Careers pages are empty shells. Its exploratory API increments a view counter and is not recommended. BambooHR needs no extra endpoint. (31 December 2026: neither is used.)
- UN Careers, Taleo, Breezy and other HTML sites had no closed example. Oracle and iCIMS were not sampled.

**Unseen jobs (39, including 2 ICARDA at 6.9 days):** 14 open, 18 closed, 7 can't tell. British Red Cross 14 open and 2 closed; IMPACT 8 closed; UN 6 can't tell; World Vision Australia 3 closed and 1 challenged; American Flood Coalition 2 closed; Recidiviz 1 closed. ICARDA: both stale jobs closed; absence expiry is locked by the half-match rule.

**Hidden jobs (8):** 7 closed, 1 can't tell (an unlisted Lever page at Common Future). Global Energy Monitor's job is closed.

**Recommendations (accepted by the owner on 31 December 2026, with the changes in the plan's "Approved changes").**

- Amend contract §6 with a per-job rule that replaces D-7's working end, re-check and unread hiding at switch-on. Keep 7 / 14 / 30 days. The "Beyond decision 2" table (section 7.1 of that file) lists every addition for the owner. A visible job is always hidden before a 30-day expiry, and hidden jobs get a check on day 30.
- Add `jobs.last_confirmed_at` and a `job_check_days` log in one migration; reuse `last_checked_at`, `link_status` and the D-7 hidden marker.
- Run once a day in C-7's `daily_loop`, finishing before the mail. Pending verdicts survive restarts. A crawl restores only the hidden jobs it saw.
- Cap 200 checks a day (or 5% of open jobs) and 50 per source. A job skipped by these caps is never hidden.
- Jobs on refusing hosts, or held back by the Sites (3) and Workday (10) host limits, count as can't tell from the third such day. Accepted on 31 December 2026.
- Brake at 40 removals a day (or 1.5%) or 80 in seven days (or 3%). Release by a dated allowance in an approved PR.
- No removals while the crawler or network looks down, judged by crawl volume, overdue sources, network errors and three control fetches. Each hide also needs a recent crawl attempt on the job's source.
- Only UN Careers skips the fetch. Oracle uses its detail GET. iCIMS, down since 17 December and expected back 6–20 January, gets a validated check in the iCIMS fix (31 December 2026: after its return).
- Day one keeps real dates: about 26 removals if iCIMS is back, up to 77 if not, under a one-time allowance. (Estimated for 22 January; no allowance is set in the build.)
- An emergency stop selects `hold`: no checks or removals, per-job restore kept, D-7 off. Returning to D-7 needs an approved PR.
- Serve the effective confirmation date as the public `last_seen_at`, outside the R-3 digest. Define D-3 "seen recently" as 14 days.
- Mail lists active and paused sources after 78 hours without a successful read, with open jobs at risk and hidden jobs.
- Expected load: 5–30 checks a day now, 50–300 at 25,000 jobs.

**Schedule approved 31 December 2026.** Build now; migration and start of the report-only week by 4 January 2027; switch-on about 13 January 2027. The search order may be built during that week, and iCIMS follows its return. The 15 January checkpoint and keeping D-7 if it slips stay.

**Schedule proposed on 30 December (superseded).** Amendment and count fix 4 January; build 5–11 January in four PRs; migration 12 January; report-only 13–19 January; switch on 22 January 2027. Then the iCIMS fix, then the search order. If switch-on slips, D-7 keeps running. Escalate to the owner on 15 January if the report-only week has not started.

**Search order (decision 3; contract text approved 31 December 2026, the design below proposed for the later build).** Undated jobs newest first by the earlier of posting date and first-seen date, roster-like titles below them. Both dates would be added to the catalogue loaders and the R-3 digest key, with `listed_on` and `roster_like` computed in `enrich_index_row`; no migration. `contracts/roster.py` matches 50 open titles (38 undated). Two expired consultancies were false matches; about 15 open roster-like titles are missed.

### End-date removal #662 (decision 4)

#662 at `15dc018f`, frontend only, merged 31 December 2026. Review PASS; CI green.

- `resolveJobPostingDates` takes `validThrough` only from the employer's `deadline`. The JobPosting markup is still emitted, without `validThrough` when there is no deadline.
- Without a deadline, an open job shows "Rolling · Open until filled" or "No deadline listed", and a closed job shows "Closed" with no date.
- "Posted" / "First seen", `datePosted`, the D-7 first-seen gate and jobs with a deadline are unchanged. The backend, the stored `working_end_at` and the D-7 re-check are untouched. Search cards, filters, landing pages and the sitemap never used the date.
- 12 of 46 tests failed on the old code; 1,123 frontend tests pass; checked in a local browser against a stub backend.
- Follow-ups in `debt-register.md`: the raw public API still returns `working_end_at` and a computed `valid_through` (to be fixed in build PR 4 of the per-job rule, approved 31 December 2026); `absoluteShare()` in `JobActions.tsx` causes a hydration mismatch that predates this PR.

### iCIMS sources (decision 5)

Investigation only, 30 December 2026 about 15:15–15:22 UTC, with 8 GETs to the employers' own sites. Nothing was changed.

**Finding.** None of the three employers has moved. Each still sends applicants to the same iCIMS address. iCIMS took all its products offline at 16:00 UTC on 17 December after a security incident and confirmed unauthorized access on 28 December. Every `careers-*.icims.com` host checked, an invented one included, chains to `dist-sdl-prd.cloud.icims.tools`, which has no address. Recovered DNS therefore shows only that iCIMS is back in general.

**Expected return** (iCIMS estimates of 29 December, read through [StatusGator](https://statusgator.com/services/icims/outages/icims-outage-takes-recruiting-and-hiring-systems-offline-HbcPdVtlDr)): first customers about 6 January, all by about 13–20 January. Waves are not public. Data is expected as of 16 December.

| Employer | Listing host | Employer's page | Hidden jobs | Jobs on 17 Dec | Next retry (about 00:01 UTC) | Later retries if still down |
| --- | --- | --- | --- | --- | --- | --- |
| SOS Children's Villages | `careers-sos-kd.icims.com` | `sos-childrensvillages.org/working-with-us` | 4 | 12 | 3 Jan | 11, 19, 27 Jan |
| NRDC | `careers-nrdc.icims.com` | `nrdc.org/careers` | 25 | 22 | 4 Jan | 12, 20, 28 Jan |
| Church World Service | `careers-cwsglobal.icims.com` | `cwsglobal.org/work-with-cws/` | 23 | 23 | 5 Jan | 13, 21, 29 Jan |

- **Retries.** The sources become eligible on 2, 3 and 4 January (01:43, 13:46 and 11:21 UTC). Since C-7 the retry runs once a day at about 00:01 UTC, so each falls on the following day unless a crawler restart in between brings it forward. All three first retries are before iCIMS's earliest estimate and will probably fail.
- **Employers.** Church World Service says its listings are temporarily unavailable and asks for applications by email meanwhile. NRDC's page has no notice and links only to iCIMS. SOS International's other vacancy pages are empty, and other adverts found belong to national members. The general reader admitted no jobs from any of these pages. The `icims` reader works on the stored test pages; support after the restoration is unconfirmed.
- **Hidden jobs.** None of the 52 is past its stored deadline, but 51 deadlines are one year after posting. All four SOS jobs may be closed: one expires by deadline on 3 January, and third-party sites give mid-December dates for two of the three Harar jobs. Three NRDC jobs were already missing on 17 December.
- **On return, under today's D-7.** The first successful crawl restores every hidden job of the source, seen or not. Unseen ones expire by absence one to three days later. If fewer than half of the restored jobs are still listed, the half-match test blocks that, which is most likely at SOS.

**Decided 31 December 2026:** keep the three sources unchanged and let the automatic retries run; the standing daily recovery approval is declined; read-only DNS check in each execution run from 6 January; validate an iCIMS check after its return (decision 4 of that day, above). That decision does not cover the other suggestions below.

**Recommendation of 30 December.** Keep all three sources unchanged and let the automatic retries run. Proposed for faster recovery from 6 January: one standing approval to 31 January for the three sources, to check DNS each working day, then for one source at a time use **Check address** without saving (continue only with reader `icims` and at least one job; stop after a 403, 429 or challenge), **Run crawl now**, and **Resume** after an `ok` or `warn` run with valid jobs. Then confirm 0 failures, a complete listing, no D-7 hidden jobs and few inserts, and four days later that unseen jobs expired. Without that approval the retries recover the sources up to eight days late.

- If iCIMS is back but the reader no longer recognises the listing or the host changed: pause the source if active, then a separate investigation, plan and PR.
- If an employer is still unreadable on 22 January: repeat the search with an investigation approval. If it has moved, add a new source under the exact organisation name and soft-delete the old one after a good first crawl. Repointing would restore all old hidden jobs under D-7.
- Validate an iCIMS check for the per-job rule once iCIMS is back. No further iCIMS hosts until then.

**Wrong Workday example in the contract.** `aidjobs-migration-contract.md` section 9 (Fetch), in the "Destination" bullet of the 6 November 2026 Workday amendment, cites Church World Service as an example of `wd{n}.myworkdaysite.com`. `wd3.myworkdaysite.com/recruiting/cws` belongs to CWS Hygiene, part of the Haniel Group, and the survey rejected it. Corrected in the amendment of 31 December 2026: the words " and Church World Service's" were removed from "(`/recruiting/{tenant}/{site}`; for example WFP's and Church World Service's)".

### P-1 synthetic scale test

#663 at `433472f2`, merged 31 December 2026: a rerunnable, local-only harness in `tools/scale-test/` (fixed seed `20261230`, outside CI, no production code). Independent review of `81784ffc`: PASS WITH NITS; all 16 findings fixed. Measured 30–31 December 2026 on a laptop against a throwaway local PostgreSQL database, calibrated on production at 2,383 open jobs (122.9 MB peak, 0.7 s typical pass).

**Verdict: fail at 25,000 jobs on pass time. Memory passes.** The pass mark is projected website memory under 800 MB and a change-only pass under 5 seconds. The verdict uses NULL `content_digest` (98.9% of production rows) and a batch of 37 changed jobs, production's 99th percentile for one 5-minute window. Memory is projected at about 630–670 MB. The pass is projected at 8.4 s conservative (the estimate the harness judges) and 5.6 s central. The central figure is within measurement noise of the limit, but every calibration the review tried landed above 5 s. For a 3-job batch it is 7.8 s conservative and about 5 s central.

Times are projected production seconds (conservative / central) unless marked local.

| Measure | 3,000 | 10,000 | 25,000 |
| --- | ---: | ---: | ---: |
| Employers | 213 | 550 | 1,287 |
| Change-only pass, 37 jobs | 2.4 / 1.6 s | 4.3 / 2.8 s | 8.4 / 5.6 s |
| Change-only pass, 3 jobs | 1.0 / 0.7 s | 3.1 / 2.0 s | 7.8 / 5.2 s |
| 37-job pass, backfilled digests | 2.8 / 1.8 s | 8.2 / 5.4 s † | 8.5 / 5.7 s |
| 3-job pass, backfilled digests | 1.2 / 0.8 s | 5.2 / 3.5 s † | 6.0 / 4.0 s |
| Full rebuild while serving | 1.4 s | 6–7 s † | 9.5 s |
| Warm restart | 1.1–1.6 s | 4.3 s | 11 s |
| Cold restart | 109 s | about 6 min (extrapolated) | about 15 min (extrapolated) |
| Memory per job | 15.0 KB | 13.9 KB | 13.5 KB |
| Local peak, change-only pass | 136 MB | 235 MB | 461 MB |
| Local peak, full rebuild | 155 MB | 294 MB | 618 MB |
| Projected memory, conservative | 199 MB | 372 MB | 630–670 MB |
| Projected memory, ordinary running | 133 MB | 233 MB | about 455 MB |
| Search, local median / p95 | 47 / 125 ms | 236 / 353 ms † | 274 / 537 ms |
| Search with facets, local median / p95 | 70 / 197 ms | 321 / 863 ms † | 713 / 2,101 ms |
| Facet counting alone, local median / p95 | 19 / 76 ms | 167 / 444 ms † | 463 / 1,195 ms |
| Sitemap build, local | 0.17 s | 1.1 s † | 1.2 s |

† From an earlier run while the laptop was slowed down; inflated, for pass times by up to about 2 times. The 3,000 backfilled figures also come from a slower stretch.

- **Calibration.** Conservative factor 0.60 (production's slowest pass over the fastest local pass); central 0.40 (median over median). Pass times were adjusted by CPU time outside the harness. The harness's own method, calibrated on a busier run, gives 10.3 / 6.7 s.
- **Limits of the measurement.** Few repeats at 25,000 (3 per pass, 1 with backfilled digests, 12 queries, so p95 is the slowest query). Treat timings as roughly ±20–30%. Cold restart above 3,000 scales production's 35.6 ms per job. The sitemap figure covers the backend feeds only.
- **Search.** The slowest search with facets at 25,000 projects to roughly 0.8–1.3 s for the backend call alone, against a 1.5 s target for a whole uncached page.
- **Where the time goes.** The incremental build is 3–4% of a pass. Refresh targets, the whole-catalogue fingerprint and rewriting the saved-facts file take about 60% of a 37-job pass.

**Recommendation (decided 31 December 2026: decision 1 of that day, above, which adds the R-3 backfill to the same step).** Neither in-memory trimming nor the 4 GB server fixes pass time: memory already passes, and the 4 GB plan keeps two vCPUs while the pass runs on one core. Keep the 2 GB server. Before the catalogue passes about 10,000 jobs, make the remaining whole-catalogue steps incremental in a separate change: reuse landing digests, make the home page searches cheaper, build the fingerprint from per-job hashes, and stop rewriting every saved fact on each pass. An unmeasured estimate puts the result near 4.5 s conservative and 3 s central. The R-3 backfill alone saves about 0.6 s. Nothing in production code was changed.

## Appendix: Auto switch for the 29 custom 7-day sources

**Status: approved by the owner and run on 31 December 2026** (29 rows committed at about 02:30 IST, 30 December 21:00:30 UTC; before-image `C:\Users\DELL\aidjobs-backups\sources-before-auto-switch-20261231-022930.json`; details in the ledger section "31 December 2026 (night)"). The owner accepted the before-image and the 27 December weekly dump in place of a fresh dump. The undo needs the owner's approval. Prepared 30 December 2026 for decision 1, apart from the C-8 merge. The same list and SQL are in the #659 body. The code blocks below are unchanged, including the "NOT RUN" comment.

### The sources

Exactly 29 sources have `crawl_frequency_days = 7`, all active: 9 created on 6 December 2026 and 20 on 7 December. None has notes, tags, metadata or a time window. Figures are from 30 December 2026, 15:17 UTC.

| # | id | Name | Created (UTC) | Open jobs | D-7 hidden | Stored interval | With cap | On Auto |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `6fb16b15-8dc0-4870-8b68-e3f84f4e7279` | 1-StopAsia Fund | 2026-12-07 09:54 | 3 | 0 | 108.6 h | 3 d | 3 d |
| 2 | `b72c9ed0-8051-48dd-a9c9-ae59d38ae70d` | AbilityPath | 2026-12-07 09:02 | 11 | 0 | 33.8 h | 3 d | 3 d |
| 3 | `6361a2f1-0c1e-4247-a521-951483cb2ac5` | Access Services | 2026-12-07 09:02 | 34 | 0 | 74.8 h | 3 d | 67.2 h |
| 4 | `ab706699-85e5-47c9-a26f-696052c51d39` | Blue Star Families | 2026-12-07 09:02 | 16 | 0 | 73.1 h | 3 d | 3 d |
| 5 | `f8e07850-5c04-47d2-b704-b76b84451748` | C4ADS | 2026-12-06 15:35 | 0 | 1 | 158.7 h | 3 d | 3 d |
| 6 | `8e16e68d-fa28-4483-ac4b-a402788b8782` | Cascade Climate | 2026-12-06 15:35 | 1 | 0 | 74.5 h | 3 d | 3 d |
| 7 | `e0222953-24c0-4281-bcce-6a824ecf80d7` | Center for Elders Independence | 2026-12-07 09:03 | 51 | 0 | 91.5 h | 3 d | 3 d |
| 8 | `8471c4ee-859b-4480-a74c-967152f97fce` | Cuso International | 2026-12-06 15:35 | 55 | 0 | 82.5 h | 3 d | 3 d |
| 9 | `282aba63-ec12-43b3-8647-19994bfb6ce3` | Destiny Rescue | 2026-12-06 15:35 | 1 | 0 | 76.4 h | 3 d | 3 d |
| 10 | `2d8db7f0-39a2-462c-9ee5-dc7fa03e3074` | Disability Rights Fund | 2026-12-06 15:35 | 2 | 0 | 83.9 h | 3 d | 3 d |
| 11 | `1a5d2b45-9891-47b8-ab8a-e001b3ba5774` | Donor Network West | 2026-12-07 09:03 | 27 | 0 | 95.5 h | 3 d | 3 d |
| 12 | `1a085795-b1bb-41b8-b0fe-e556b83599df` | Ekō (SumOfUs) | 2026-12-06 15:35 | 1 | 0 | 73.8 h | 3 d | 3 d |
| 13 | `aeaa499e-9df0-4c83-b1a5-81463ca7272a` | Granum Foundation | 2026-12-07 09:02 | 4 | 0 | 102.5 h | 3 d | 3 d |
| 14 | `d5b5279e-ab5b-4513-8d57-e1eae25a7f55` | Harriett Buhai Center for Family Law | 2026-12-07 09:02 | 3 | 0 | 96.3 h | 3 d | 3 d |
| 15 | `a6d18b9d-f2a9-488a-9984-0a4f67df17c1` | iDE Global | 2026-12-06 15:35 | 6 | 0 | 94.6 h | 3 d | 3 d |
| 16 | `e60df37c-deeb-40b0-8fd8-03c9b24fe6af` | Imagine Worldwide | 2026-12-07 09:02 | 4 | 0 | 84.2 h | 3 d | 3 d |
| 17 | `ed39dc1e-c6f4-4b68-8977-039844486d6d` | Mercy for Animals | 2026-12-07 09:02 | 2 | 0 | 90.6 h | 3 d | 3 d |
| 18 | `f4c9b31a-6953-4d72-9092-22506c4603d1` | MidPen Housing Corporation | 2026-12-07 09:02 | 37 | 0 | 86.0 h | 3 d | 48.0 h |
| 19 | `a22bcd70-9994-43c5-b926-e00a0f707f1c` | Mission Bit | 2026-12-07 09:02 | 4 | 0 | 91.1 h | 3 d | 3 d |
| 20 | `61454c52-29a2-4c63-b53f-94ef900edf89` | Mozilla Foundation | 2026-12-06 15:37 | 129 | 0 | 103.3 h | 3 d | 30.5 h |
| 21 | `0870f96e-9f45-4172-9e97-a2891d9f0d41` | News Revenue Hub | 2026-12-07 09:02 | 0 | 1 | 178.8 h | 3 d | 3 d |
| 22 | `36636ad8-6cac-4007-9696-dfa8002679cd` | Pacific Environment | 2026-12-06 15:36 | 2 | 0 | 79.4 h | 3 d | 3 d |
| 23 | `a7e8b829-fcc8-429b-bed0-9679d87ec280` | Pacific Legal Foundation | 2026-12-07 09:02 | 5 | 0 | 91.3 h | 3 d | 3 d |
| 24 | `ae3eb2ca-99df-44be-a97d-eb3ca1d19338` | Recidiviz | 2026-12-07 09:02 | 13 | 0 | 95.0 h | 3 d | 3 d |
| 25 | `858a7753-d588-4260-a349-cd5b6708f6e8` | Thorn | 2026-12-07 09:02 | 5 | 0 | 81.5 h | 3 d | 3 d |
| 26 | `306e8e09-685b-4bfc-8a1d-f2ddaa7ae691` | Tipping Point Community | 2026-12-07 09:02 | 3 | 0 | 86.3 h | 3 d | 3 d |
| 27 | `885bfa5f-6740-47ea-b339-afeca9f09f23` | Trust for Public Land | 2026-12-07 09:54 | 0 | 0 | 171.5 h | 7 d | 14 d |
| 28 | `392da2f4-4836-4f5b-af5d-388751bac139` | Unitary Fund | 2026-12-07 09:02 | 1 | 0 | 85.6 h | 3 d | 3 d |
| 29 | `e79fc7f6-f8b4-4fff-b6af-32ede0b82e0d` | Westcoast Childrens Clinic | 2026-12-07 09:02 | 8 | 0 | 13.7 h | 3 d | 3 d |

- No non-active source is at 7 days. The six non-active sources are already on Auto: Church World Service, Natural Resources Defense Council, Oxfam GB and SOS Children's Villages (paused), Evidence Action and World Bank Group (deleted). Kiva (1 day) is left alone.
- 3 is the value the admin form stores for Auto, and the backend treats it as automatic.
- Effect: 66.8 to 67.4 crawls a day. Four sources change interval: Mozilla Foundation 30.5 h, MidPen Housing Corporation 48 h, Access Services 67.2 h and Trust for Public Land (no jobs) 14 days. The mail's overdue threshold for these sources moves to their org-type default.
- `sources` has no user triggers (only PostgreSQL's internal foreign-key triggers), rules, event triggers or publications. No cache or restart is involved.

### Guarded SQL

One transaction. A row changes only if its id is listed, its value is 7, it is active and it was created on 6 or 7 December 2026 (UTC). Unless exactly those 29 rows change, everything rolls back and the error names the missing ids. Only `crawl_frequency_days` changes; `updated_at` and `next_run_at` are left alone. The SQL is copied unchanged; its comment's `auto-switch.md` is the working note this appendix records. SHA-256 of the block (LF line endings, final newline): `6ab5145d1ac4ceb4aa93850a1326e93c710a2be87a9a64e4dda72f2cb7f1ca9c`.

```sql
-- C-8: move 29 active sources from a custom 7 days to Auto (stored as 3).
-- NOT RUN. Needs its own owner approval.
-- Changes only sources.crawl_frequency_days. Any failed check raises an error and
-- rolls back the whole transaction. Run as aidjobs_app on the server (see auto-switch.md).

BEGIN;

SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';

DO $switch$
DECLARE
    wanted uuid[] := ARRAY[
        '6fb16b15-8dc0-4870-8b68-e3f84f4e7279',  -- 1-StopAsia Fund
        'b72c9ed0-8051-48dd-a9c9-ae59d38ae70d',  -- AbilityPath
        '6361a2f1-0c1e-4247-a521-951483cb2ac5',  -- Access Services
        'ab706699-85e5-47c9-a26f-696052c51d39',  -- Blue Star Families
        'f8e07850-5c04-47d2-b704-b76b84451748',  -- C4ADS
        '8e16e68d-fa28-4483-ac4b-a402788b8782',  -- Cascade Climate
        'e0222953-24c0-4281-bcce-6a824ecf80d7',  -- Center for Elders Independence
        '8471c4ee-859b-4480-a74c-967152f97fce',  -- Cuso International
        '282aba63-ec12-43b3-8647-19994bfb6ce3',  -- Destiny Rescue
        '2d8db7f0-39a2-462c-9ee5-dc7fa03e3074',  -- Disability Rights Fund
        '1a5d2b45-9891-47b8-ab8a-e001b3ba5774',  -- Donor Network West
        '1a085795-b1bb-41b8-b0fe-e556b83599df',  -- Eko (SumOfUs)
        'aeaa499e-9df0-4c83-b1a5-81463ca7272a',  -- Granum Foundation
        'd5b5279e-ab5b-4513-8d57-e1eae25a7f55',  -- Harriett Buhai Center for Family Law
        'a6d18b9d-f2a9-488a-9984-0a4f67df17c1',  -- iDE Global
        'e60df37c-deeb-40b0-8fd8-03c9b24fe6af',  -- Imagine Worldwide
        'ed39dc1e-c6f4-4b68-8977-039844486d6d',  -- Mercy for Animals
        'f4c9b31a-6953-4d72-9092-22506c4603d1',  -- MidPen Housing Corporation
        'a22bcd70-9994-43c5-b926-e00a0f707f1c',  -- Mission Bit
        '61454c52-29a2-4c63-b53f-94ef900edf89',  -- Mozilla Foundation
        '0870f96e-9f45-4172-9e97-a2891d9f0d41',  -- News Revenue Hub
        '36636ad8-6cac-4007-9696-dfa8002679cd',  -- Pacific Environment
        'a7e8b829-fcc8-429b-bed0-9679d87ec280',  -- Pacific Legal Foundation
        'ae3eb2ca-99df-44be-a97d-eb3ca1d19338',  -- Recidiviz
        '858a7753-d588-4260-a349-cd5b6708f6e8',  -- Thorn
        '306e8e09-685b-4bfc-8a1d-f2ddaa7ae691',  -- Tipping Point Community
        '885bfa5f-6740-47ea-b339-afeca9f09f23',  -- Trust for Public Land
        '392da2f4-4836-4f5b-af5d-388751bac139',  -- Unitary Fund
        'e79fc7f6-f8b4-4fff-b6af-32ede0b82e0d'   -- Westcoast Childrens Clinic
    ]::uuid[];
    changed uuid[];
BEGIN
    IF current_user <> 'aidjobs_app' THEN
        RAISE EXCEPTION 'refused: run as aidjobs_app, not %', current_user;
    END IF;
    IF (SELECT count(DISTINCT w) FROM unnest(wanted) w) <> 29 THEN
        RAISE EXCEPTION 'refused: the id list must hold 29 distinct ids';
    END IF;

    WITH updated AS (
        UPDATE public.sources
        SET crawl_frequency_days = 3
        WHERE id = ANY (wanted)
          AND crawl_frequency_days = 7
          AND status = 'active'
          AND created_at >= '2026-12-06 00:00:00+00'
          AND created_at <  '2026-12-08 00:00:00+00'
        RETURNING id
    )
    SELECT coalesce(array_agg(id), '{}') INTO changed FROM updated;

    IF cardinality(changed) <> 29 OR NOT (changed @> wanted AND changed <@ wanted) THEN
        RAISE EXCEPTION 'rolled back: % of 29 rows matched; missing %',
            cardinality(changed),
            ARRAY(SELECT unnest(wanted) EXCEPT SELECT unnest(changed));
    END IF;

    RAISE NOTICE 'crawl_frequency_days 7 -> 3 on % sources', cardinality(changed);
END
$switch$;

COMMIT;
```

### Undo SQL

Puts the same 29 rows back from 3 to 7 with the same guard and no status check. Intervals computed while on Auto stay until each source's next run finishes. If one of the 29 has since been given another interval or permanently removed, the undo refuses all of them, and restoring the rest needs a hand-edited file. SHA-256: `dc56900d0b4d87d968eff33ee20b48ae66704f31ff65fc271b9a63aa23482f59`.

```sql
-- C-8 undo: put the same 29 sources back from Auto (3) to a custom 7 days.
-- No status check, so a source paused since the switch can still be restored.
-- Changes only sources.crawl_frequency_days. Any failed check raises an error and
-- rolls back the whole transaction. Run as aidjobs_app on the server (see auto-switch.md).

BEGIN;

SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';

DO $switch$
DECLARE
    wanted uuid[] := ARRAY[
        '6fb16b15-8dc0-4870-8b68-e3f84f4e7279',  -- 1-StopAsia Fund
        'b72c9ed0-8051-48dd-a9c9-ae59d38ae70d',  -- AbilityPath
        '6361a2f1-0c1e-4247-a521-951483cb2ac5',  -- Access Services
        'ab706699-85e5-47c9-a26f-696052c51d39',  -- Blue Star Families
        'f8e07850-5c04-47d2-b704-b76b84451748',  -- C4ADS
        '8e16e68d-fa28-4483-ac4b-a402788b8782',  -- Cascade Climate
        'e0222953-24c0-4281-bcce-6a824ecf80d7',  -- Center for Elders Independence
        '8471c4ee-859b-4480-a74c-967152f97fce',  -- Cuso International
        '282aba63-ec12-43b3-8647-19994bfb6ce3',  -- Destiny Rescue
        '2d8db7f0-39a2-462c-9ee5-dc7fa03e3074',  -- Disability Rights Fund
        '1a5d2b45-9891-47b8-ab8a-e001b3ba5774',  -- Donor Network West
        '1a085795-b1bb-41b8-b0fe-e556b83599df',  -- Eko (SumOfUs)
        'aeaa499e-9df0-4c83-b1a5-81463ca7272a',  -- Granum Foundation
        'd5b5279e-ab5b-4513-8d57-e1eae25a7f55',  -- Harriett Buhai Center for Family Law
        'a6d18b9d-f2a9-488a-9984-0a4f67df17c1',  -- iDE Global
        'e60df37c-deeb-40b0-8fd8-03c9b24fe6af',  -- Imagine Worldwide
        'ed39dc1e-c6f4-4b68-8977-039844486d6d',  -- Mercy for Animals
        'f4c9b31a-6953-4d72-9092-22506c4603d1',  -- MidPen Housing Corporation
        'a22bcd70-9994-43c5-b926-e00a0f707f1c',  -- Mission Bit
        '61454c52-29a2-4c63-b53f-94ef900edf89',  -- Mozilla Foundation
        '0870f96e-9f45-4172-9e97-a2891d9f0d41',  -- News Revenue Hub
        '36636ad8-6cac-4007-9696-dfa8002679cd',  -- Pacific Environment
        'a7e8b829-fcc8-429b-bed0-9679d87ec280',  -- Pacific Legal Foundation
        'ae3eb2ca-99df-44be-a97d-eb3ca1d19338',  -- Recidiviz
        '858a7753-d588-4260-a349-cd5b6708f6e8',  -- Thorn
        '306e8e09-685b-4bfc-8a1d-f2ddaa7ae691',  -- Tipping Point Community
        '885bfa5f-6740-47ea-b339-afeca9f09f23',  -- Trust for Public Land
        '392da2f4-4836-4f5b-af5d-388751bac139',  -- Unitary Fund
        'e79fc7f6-f8b4-4fff-b6af-32ede0b82e0d'   -- Westcoast Childrens Clinic
    ]::uuid[];
    changed uuid[];
BEGIN
    IF current_user <> 'aidjobs_app' THEN
        RAISE EXCEPTION 'refused: run as aidjobs_app, not %', current_user;
    END IF;
    IF (SELECT count(DISTINCT w) FROM unnest(wanted) w) <> 29 THEN
        RAISE EXCEPTION 'refused: the id list must hold 29 distinct ids';
    END IF;

    WITH updated AS (
        UPDATE public.sources
        SET crawl_frequency_days = 7
        WHERE id = ANY (wanted)
          AND crawl_frequency_days = 3
        RETURNING id
    )
    SELECT coalesce(array_agg(id), '{}') INTO changed FROM updated;

    IF cardinality(changed) <> 29 OR NOT (changed @> wanted AND changed <@ wanted) THEN
        RAISE EXCEPTION 'rolled back: % of 29 rows matched; missing %',
            cardinality(changed),
            ARRAY(SELECT unnest(wanted) EXCEPT SELECT unnest(changed));
    END IF;

    RAISE NOTICE 'crawl_frequency_days 3 -> 7 on % sources', cardinality(changed);
END
$switch$;

COMMIT;
```

### Role and route

- Role `aidjobs_app`, through the backend's `AIDJOBS_DB_URL` on the Lightsail server, as earlier approved backfills ran. `scripts/apply_sql.py`, `scripts/migrate.py`, `aidjobs_readonly` and 29 separate admin edits were rejected.
- The runner below is piped over ssh stdin to `cd ~/AidJobs/apps/backend && PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -`, with no automatic retry. Nothing is written on the server. `dry-run` swaps COMMIT for ROLLBACK.

```python
import sys
import psycopg2
from dotenv import dotenv_values

SQL = __SQL__
MODE = __MODE__  # "dry-run" or "apply"
ROLE = "aidjobs_app"

body = SQL.rstrip()
assert body.endswith("COMMIT;") and body.count("COMMIT;") == 1
if MODE == "dry-run":
    body = body[: -len("COMMIT;")] + "ROLLBACK;"
elif MODE != "apply":
    sys.exit("unknown mode")

try:
    conn = psycopg2.connect(dotenv_values(".env")["AIDJOBS_DB_URL"], connect_timeout=10)
except Exception as exc:
    sys.exit(f"could not connect: {type(exc).__name__}")

conn.autocommit = True  # the SQL file owns BEGIN and COMMIT
cur = conn.cursor()
code = 0
try:
    cur.execute("SELECT current_user, current_database()")
    user, db = cur.fetchone()
    print(f"connected as {user} to {db}; mode {MODE}")
    if user != ROLE or db != "aidjobs":
        sys.exit("refused: unexpected role or database")
    cur.execute(body)
    for note in conn.notices:
        print(note.strip())
    print("committed" if MODE == "apply" else "dry run: rolled back")
except psycopg2.Error as exc:
    code = 1
    print("failed:", (exc.pgerror or type(exc).__name__).strip())
    if conn.closed or not exc.pgcode:
        print("connection lost: outcome unknown, check with a read-only query before retrying")
    else:
        cur.execute("ROLLBACK")
        print("rolled back")
finally:
    if not conn.closed:
        try:
            cur.execute("SELECT crawl_frequency_days, count(*) FROM public.sources GROUP BY 1 ORDER BY 1")
            print("sources by crawl_frequency_days:", cur.fetchall())
        except psycopg2.Error as exc:
            print("could not read back:", type(exc).__name__)
    conn.close()
sys.exit(code)
```

### Steps after the owner's approval

Run after C-8 is live.

1. Save a read-only before-image: `SELECT id, org_name, status, crawl_frequency_days, created_at, updated_at, last_crawled_at, next_run_at FROM sources WHERE crawl_frequency_days = 7 ORDER BY org_name`. Expect these 29 rows. Confirm the newest weekly dump exists; a fresh full dump is not recommended for a one-column change.
2. Check the SHA-256 of the SQL being used against the value above and stop if it differs. Build the runner with `__SQL__` set to the SQL as a Python string literal and `__MODE__` set to `'dry-run'`.
3. Dry run (it takes row locks briefly, so it belongs inside the approval). Expect `connected as aidjobs_app to aidjobs`, `crawl_frequency_days 7 -> 3 on 29 sources` and `dry run: rolled back`.
4. Apply once with `__MODE__` set to `'apply'`. Expect `committed` and no rows left at 7.
5. Reload any open admin sources page, because the edit form always sends `crawl_frequency_days` and a page loaded before the switch would write 7 back on its next save. Then confirm read-only that the 29 ids are at 3, and check the Auto label on one `/admin/sources/[id]` page.
6. Record the result in the ledger.

After a guard error nothing changed: stop and report the named ids. If the connection drops, check read-only before any retry. Undo uses the same steps with the undo SQL.

Rehearsed on a throwaway local database: the unmodified SQL refused the local role; with the role swapped in a copy, the dry run and each guard failure rolled back, apply changed exactly 29 rows, a second apply was refused and undo restored the table exactly.
