# Search stale rows while a replacement search loads (the "soft-race" residual)

Status: **Done** (12 December 2026). Merged in PR #492 as `a319eb9c` at approved head `570c75e2dd122ec335f1ce192889abd2fe5184f2`. The live check passed on the preview (desktop and phone); see the ledger.
Approved by the user on 12 December 2026 ("approve this plan as written"): the build, the review and the review fixes only.

## Problem (investigated 12 December 2026)

The original soft-race (a late idle revalidate overwriting a newer search) was fixed in PR #463 with the key and generation guards. The final state has been correct in every live check. What remained:

1. In replace mode `runFetch` keeps the previous rows while a new query loads (PR #466, so the warming retry never blanks the list). The new chips are on screen, the old query's rows stay, and the only loading notice sits below all rows. Live checks showed 9 to 17 seconds of this. The old total, facets, Closing count and Closing aside stay too.
2. Latent bug in the same window: `loadMore` checked only `loadingMore`. Scrolling to the bottom or tapping "Load more" during a replacement search aborted it, fetched page 2 of the new query and appended it to the old query's rows.
3. Not a cause: Recent restore sets everything in one handler (one render, one fetch).

## What was built (frontend only)

- `useDiscoveryList` tracks `listKey`, the query key the held rows answer (the seed answers the mount query). It is set on replace or soft success and cleared on failure or when nothing is held. It exposes `listStale` (rows answer another query) and `closingPending` (Closing numbers belong to a previous query; a failed Closing meta ends the pending state).
- Rows stay in state, so the warming retry, failure handling and "no seed restore after settle" are unchanged. Only the display changes.
- `hasMore` and `loadMore` use `canLoadMore`: refused while rows are stale, a replacement is loading, or a page is loading. An append response is dropped when the held rows do not answer its key.
- `PublicSite`: stale rows are dimmed, not clickable and `aria-busy`, with an "Updating results…" line above them. The "Show N jobs" counts (pills and the phone filter sheet) show no number while stale. The Closing aside is dimmed and the "N close within 10 days" count is hidden (or "…") while Closing is pending. "No jobs match" is not shown for a stale list.
- Pure helpers in `discoveryListState.ts`: `listIsStale`, `canLoadMore`, `isClosingPending`. Tests in `searchSoftRace.test.ts`.

## Safeguards kept

Warming retry; no seed restore after a settle; Saved view unchanged; first paint unchanged; no backend, crawl or reindex change.

## Rejected

Clearing rows on a query change (flicker, loses scroll, undoes #466); spinner only (same); caching the unfiltered first page for Clear (separate optimisation).

## Live check (separate approval)

On the Vercel preview with added network latency: Recent A to B, composer commit A to B, Clear, three rapid switches, scroll to the bottom and tap Load more during loading, desktop and phone; final rows and totals compared with direct API results.