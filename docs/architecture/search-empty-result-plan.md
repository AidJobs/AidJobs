# Empty discovery results — plan

**Status:** Done — merged [PR #480](https://github.com/AidJobs/AidJobs/pull/480) as `c5426e6a` at approved head `0492f8c691b7e0b4f9220345b608e3b6345d759a`. Closing aside follow-on in `search-closing-aside-plan.md`.  
**Branch:** `fix/search-empty-result` from `origin/main`  
**Out of scope:** match rules; country promotion; warming retry; soft-race on rapid Recent/composer switches.

## 1. Problem (Verified 11 December 2026)

On www, a composer search whose index result is `total: 0` leaves the previous list on screen and keeps the previous Closing count. The same happens after a failed list request. “No jobs match” does not appear. Examples: `zzqxvnotajob`; `wash at` + United Kingdom; Officer + Internships; UNICEF AND United Kingdom.

The homepage seed is restored whenever the interactive list becomes empty. That refill also restores the unfiltered facets. A Closing count of zero then falls back to that unfiltered soon count.

## 2. Goal

A search that returns no jobs shows **No jobs match**, with Closing empty or zero for that same search. A failed new search keeps the existing failure state. The homepage seed still fills the list only before the first interactive settle.

## 3. Build

1. Restore the homepage seed only before the first seed apply or the first fetch settle.
2. After Closing meta for the current query arrives, show that soon count, including zero.
3. Keep the rows already on screen while a replacement search is loading.
4. Tests for the first-load seed, a zero-result search, a failed search, and a settled Closing count of zero.
5. Live check and merge wait for their own approvals.

## 4. Safeguards

- No crawl; no database write; no reindex.
- Do not change match, promotion, or mention query semantics.
