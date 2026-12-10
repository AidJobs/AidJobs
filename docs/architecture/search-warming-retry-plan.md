# Search warming auto-retry — plan

**Status:** Plan approved 10 December 2026 — Built (awaiting live check / merge)  
**Branch (when building):** `fix/search-warming-retry` from current `origin/main`  
**Out of scope:** soft-race on rapid Recent/composer switches; always-on Render; backend index rebuild speed; `source=none` behaviour.

## 1. Problem (Verified 10 December 2026)

After a Render free-tier wake, discovery answers `200` with `data.source: "warming"` and empty items while the UX-11 in-memory index rebuilds (PR #436). The frontend **rejects** warming immediately (`searchDiscoveryPage` / `loadJobs`), so:

- Home soft-revalidate or first fetch fails → “Jobs could not be loaded” / Try again, or an empty Closing strip.
- Composer Search / Recent during that window looks dead on **phone and desktop** (same code path).
- Once `search_index` is `ready`, the same Search works (live check: `wash` → 7).

Warming is correct on the backend (health check must not block). The gap is frontend: one reject, no wait.

## 2. Goal

While the index is warming, **poll the same discovery request** until `source` is a real index (or budget exhausted), instead of failing once. Keep showing a useful UI during the wait when we already have an ISR seed.

## 3. Recommendation (do this)

**Retry warming inside `searchDiscoveryPage`** (primary interactive path), same place as 429/503 retries:

1. After a successful JSON parse, if `data.source === 'warming'`, wait (fixed ~2.5s), re-fetch the **same** URL, up to a capped budget (~12 attempts ≈ 30s), honouring `AbortSignal` / `timeoutMs`.
2. If a later attempt returns `source` other than `warming`/`none`, proceed as today.
3. If still warming after the budget, throw `search index warming` (existing message) → existing failed / soft-no-op behaviour.
4. Keep **`source=none` as an immediate throw** (permanent empty — not a wait state).
5. In `useDiscoveryList` **replace** mode: do **not** clear `listJobs` / match total until the first **non-warming** success or a definitive failure (so ISR seed / previous results stay visible under “Loading jobs…” while polling). Soft mode already keeps seed on failure; with retries it will usually succeed after ready.
6. Mirror the same warming retry in `loadJobs` `assertSearchPage` / page fetch (SSR / legacy open-jobs) so cold boot does not flash a hard empty catalog when that path runs.
7. Unit tests: warming then ready → success; warming until budget → throw; `none` still immediate; abort mid-wait; existing non-warming tests unchanged.
8. Copy: while `load === 'loading'` and we still have seed rows, keep the list; optional muted line is **not** required if Loading jobs… already shows for empty replace — prefer keep-seed (step 5) over new copy.
9. Records: ledger note when Done; this plan Status Done; no UX-plan step required (ops/reliability follow-on to #436).

**Rejected alternatives**

| Alternative | Why not |
|---|---|
| Poll `/api/healthz` then one search | Extra round-trip; search can still be warming for a beat after health flips; same-URL retry is enough |
| Retry only in `useDiscoveryList` | Closing meta + catalog + soft would still fail once |
| Soft-race fix in the same PR | Separate bug; do not mix |
| Backend delay until ready | Undoes #436 health-check fix |

## 4. Build order (one PR)

1. Branch from up-to-date `origin/main`.
2. `discoverySearch.ts`: warming retry loop + constants (`WARMING_RETRY_DELAY_MS`, `WARMING_MAX_ATTEMPTS`); inject `sleepImpl` already present.
3. `useDiscoveryList.ts`: defer clear-on-replace until success / non-warming failure (generation + key guards unchanged).
4. `loadJobs.ts`: same warming retry on page fetch (shared delay helper preferred — export from `loadJobs` or a tiny shared util next to `retryDelayMs`).
5. Tests: `discoverySearch.test.ts` (+ `loadJobs` tests if present for warming).
6. Independent review + review fixes on the same branch.
7. Live check on Vercel preview: normal search (`wash`); if preview hits a warm production API, confirm no regression. Warming path is unit-tested; optional note that production cold wake is hard to force on preview.
8. Merge only at a named head after approval; then ledger + this plan Done in a records commit or same PR if small.

## 5. Safeguards

- No crawl; no DB write; no reindex.
- Do not change match / promote / mention query semantics.
- Do not lengthen Render health-check path.
- Abort must cancel sleeps (existing `sleepImpl` + signal).
- Cap retries so a stuck warming state still surfaces Try again after ~30s.

## 6. Acceptance

- Unit: warming→ready succeeds; endless warming fails after budget; `none` fails immediately.
- Manual (www or preview once API ready): composer Search `wash` still returns WASH-only list; Closing inherits.
- Cold wake (when it happens): home keeps seed or shows Loading, then settles to ready without a mandatory manual refresh.

## 7. After this (not this PR)

- Soft-race: stale unfiltered response overwriting a newer filtered list / counts — separate investigate if it still bites after this.
