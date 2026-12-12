# Closing aside after an empty soon result — plan

**Status:** Done — merged [PR #480](https://github.com/AidJobs/AidJobs/pull/480) as `c5426e6a` at approved head `0492f8c691b7e0b4f9220345b608e3b6345d759a`
**Branch:** `fix/search-empty-result` (PR #480), on top of `a9561c2f`
**Out of scope:** match rules; country promotion; warming retry; soft-race on rapid Recent or composer switches; suggestion-count scope; the empty-list and Closing-count fixes already on this branch.

## 1. Problem (Verified 11 December 2026)

The live check of PR #480 on the Vercel preview found that a search with no jobs closing in the next 10 days still shows the homepage Closing seed in the desktop aside.

The Closing count control correctly shows 0. The aside still reads "Closing in the next 10 days" and "100 roles", and still lists the previous unfiltered closing jobs, including ASSOCIATE LIAISON OFFICER.

Seen after `zzqxvnotajob`, and again after Climate + Nature Conservancy, which returns one job and a Closing count of 0. The same leftover appeared after water + Health, which returns no jobs.

Cause: the desktop aside renders `ClosingSoon` only while `closingDayGroups` has days, or while a Closing day is loading. A settled soon result with no days falls through to `closingFallback`, which is the homepage seed panel (`InitialJobsClosingSoon`). That seed panel counts its own rows, so it shows 100 roles rather than the current soon count.

Phone Closing view already stayed empty with count 0 after the nonsense search. This plan keeps that phone result.

## 2. Goal

After Closing meta for the current search has arrived, the desktop aside shows that search's Closing jobs. When that search has no jobs closing in the next 10 days, the aside shows 0 roles and "No deadlines in the next 10 days." It does not show the homepage Closing seed.

The homepage Closing seed still appears only before the first Closing meta settle, so the first paint keeps its current panel.

## 3. Build

1. Add a small display rule, next to the existing Closing count rule, that says when the homepage Closing seed may still be shown: only before Closing meta for the current query has arrived, and only while the aside has no day groups and is not loading a day.
2. In `PublicSite`, use that rule for the desktop aside.
   - Before the first current-query Closing meta, keep the seed panel when there are no groups and no day load.
   - After that meta arrives with day groups, show those groups and the current soon count.
   - After that meta arrives with no day groups, show the empty Closing panel: 0 roles, and "No deadlines in the next 10 days."
   - While a replacement search is loading and the new Closing meta has not arrived, keep the aside already on screen. Do not swap in the homepage seed.
3. If Closing meta for the current query fails, do not fall back to the homepage seed after the first settle. Leave the empty Closing panel when the current query has no day groups.
4. Leave the phone Closing list, saved jobs, day selection, and the open-job detail panel as they are, except that day groups and day jobs continue to come from the current query.
5. Tests:
   - The seed Closing panel is allowed before the first Closing meta settle.
   - The seed Closing panel is not allowed after current-query Closing meta is ready and there are no day groups.
   - The seed Closing panel is not allowed while a later search is still waiting and previous groups are still on screen.
   - A settled empty soon result displays 0 roles.
   - Source checks that the aside uses the new rule, and that the existing empty-result tests still pass.
6. Review, then review fixes, stay inside this approval once the plan is approved.
7. Live check and merge wait for their own approvals. The live check covers desktop and phone, the empty searches from the PR #480 check, a search with jobs but none closing soon, a search with soon jobs, Clear, and the first homepage Closing panel.

## 4. Safeguards

- No crawl; no database write; no reindex.
- Do not change match, promotion, or mention query semantics.
- Do not merge, and do not write ledger Done records, until those steps are separately approved.
- Leave the main folder's local ledger and SEO files untouched.

## 5. Approval

Approval of this plan covers the build, the review, and the review fixes on `fix/search-empty-result`. It does not cover the live check or the merge.