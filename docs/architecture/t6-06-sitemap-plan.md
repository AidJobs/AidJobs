# T6-06 Sitemap scale and failure behaviour — plan

**Status:** Plan approved; **build in progress** on `td/t6-06-sitemap` (PR follows).  
**Debt item:** `technical-debt-plan.md` T6-06 (P0 before 5,000 open jobs).  
**Base tip when written:** `origin/main` = `523bc70f` (PR #564 Gate 8 FK). Build base: `465649c1`.  
**Branch for this plan file:** originally `docs/t6-06-sitemap-plan`; also landed with the build PR.  
**Out of scope for this build PR:** production crawl / jobs DB write / reindex / Lightsail deploy-script changes; synthetic **25k proof run** (describe only; run later under G4 / capacity). Ledger / `AGENTS.md` catch-up owned by Agent D — not this PR.

---

## 1. Findings (Verified in code at `523bc70f`)

### 1.1 Hard cap at 5,000 open jobs

| Fact | Where |
|---|---|
| Search page size is **100** | `apps/frontend/lib/site/loadJobs.ts` `PAGE_SIZE = 100`; backend clamps `size` to `max(1, min(100, size))` in `app/search.py` and `app/public_search_index.py` |
| Frontend stops after **50** pages | `loadJobs.ts` `MAX_PAGES = 50` → `lastPage = Math.min(MAX_PAGES, Math.ceil(total / PAGE_SIZE))` |
| Completeness check then **fails** | After paging: `if (seen.size < total) throw …` — so at **>5,000** open jobs the loader fetches at most 5,000 ids and **throws** (does not silently truncate) |
| Sitemap is the only production caller of the full dump | Comment on `loadOpenJobs`: “sitemap / legacy full dump only”; home uses `searchDiscoveryPage` (≤100) |

**Effect above 5k:** sitemap’s `try/catch` swallows the throw and returns **only** home / about / privacy — **every job URL disappears** from the published sitemap until a later rebuild succeeds under the cap. That is worse than truncation.

**At 25k with today’s design:** `ceil(25000/100) = 250` search calls (plan text), concurrency 6, shared 55s deadline — timeout and rate-limit pressure (T6-04) even if `MAX_PAGES` were raised.

### 1.2 Failure behaviour today (opposite of “last good”)

| Path | Behaviour |
|---|---|
| `app/sitemap.ts` jobs load fails | `console.warn`; **continues**; returns static (+ landings if that load succeeded) |
| `app/sitemap.ts` landings fail | Same: warn and omit landings |
| Home ISR (`app/(site)/page.tsx`) | Production **throws** so Next keeps the previous good cached page |
| Sitemap cache | `export const revalidate = 600` — a thin “no jobs” sitemap **can replace** a full one for ~10 minutes (and stay stale longer via SWR) |

Test that documents the thin-sitemap path: `siteSearchFiles.test.ts` — “keeps the homepage in the sitemap when open jobs cannot be loaded” expects only the three static URLs.

**Zero jobs:** `assertSearchPage` throws on `total <= 0` / `source=none` / warming (discovery falls back once). Sitemap still **catches** and publishes a job-less sitemap. **No alert** (no Resend / health hook on this path). Contrast: backup / crawl-health already use Resend on the backend (`app/crawl_health.py`).

### 1.3 How the sitemap is built today

```9:52:apps/frontend/app/sitemap.ts
export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  // static home, about, privacy
  // loadOpenJobs({ discovery: true }) → jobPath(title, id) for each
  // loadLandingsCatalog → indexable landing paths
  // errors → warn, still return entries
}
```

- Single Next `app/sitemap.ts` → one `/sitemap.xml` (no sitemap **index**, no `generateSitemaps`).
- Discovery-first (W-57): reads the in-memory index; on failure (except timeout) falls back to the DB search path inside the same deadline (`loadJobs.ts` `loadOpenJobs`).
- URL shape: `/jobs/{slug}-{uuid}` via `jobPath` / `slugifyJobTitle` (`lib/site/jobPath.ts`) — needs **title + id** (not id alone).
- `robots.ts` already points at `${SITE_URL}/sitemap.xml`.

### 1.4 Debt wording (accepted direction)

From `technical-debt-plan.md` T6-06 / Done-when:

> Light dedicated feed (id, slug inputs, last-seen); sitemap index of ≤10,000 URLs per file; keep the last good sitemap on failure; alert if zero jobs.  
> Done when: lists every open job above 5,000 (**tested with 25,000 synthetic jobs**), keeps last good on failure, alerts on zero.

G8 later wants sitemap size in daily mail / provider alarms; T6-06 is the P0 behaviour fix, not the full telemetry package.

### 1.5 Collisions (this investigation)

| Area | Status |
|---|---|
| Main folder dirty | `AGENTS.md`, `docs/architecture/progress-ledger.md` (Agent D docs catch-up) — **not touched** |
| Sitemap / `loadJobs` / search index files | Clean on main; **no other worktree** had dirty copies of those paths when checked |
| This plan | Separate worktree `AidJobsGit-t6-06-sitemap-plan`, branch `docs/t6-06-sitemap-plan` only |

---

## 2. Recommended design

### 2.1 Recommendation (do this)

**A. Light dedicated sitemap feed (backend, index-backed)**  
Add a public read-only route, e.g. `GET /api/sitemap/jobs`, that:

- Reads the **same in-memory open-job catalogue** discovery already uses (no full DB catalogue scan; respects W-57).
- Returns only what the sitemap needs: `id`, `title` (slug input), `last_seen_at`, plus `total` / paging cursor.
- Supports large pages (recommend **1,000–5,000** items per response, capped) or a cursor so **25k fits in a handful of requests**, not 250.
- While the index is warming: answer like discovery (`source=warming` or **503 + Retry-After**), never `ok` with `total: 0`.
- Stable order (e.g. by `id`) so chunked sitemaps are deterministic across rebuilds.

Frontend: new loader (do **not** overload interactive `loadOpenJobs` forever). Build URLs with existing `jobPath(title, id)`. Landings stay on the existing catalog call (small).

**B. Sitemap index, ≤10,000 URLs per file**  
Use Next.js App Router `generateSitemaps` + per-id `sitemap(id)` (Next 16 already in repo):

| Sitemap id | Contents | Cap |
|---|---|---|
| `0` | Home, about, privacy + indexable landings | Well under 10k |
| `1…N` | Open job URLs in chunks of **≤10,000** | Google allows 50k; debt chooses 10k |

`robots.ts` keeps pointing at `/sitemap.xml` (Next serves the index when `generateSitemaps` is used). Confirm on a preview deploy that GSC still sees the index.

**C. Keep last good on failure**  
Match home ISR: on feed/catalog failure, incomplete set, or warming exhausted → **throw** in production so the previous cached sitemap (index + children) is retained. Soft-fail only for `NEXT_PHASE === phase-production-build` / `next dev` (same pattern as `page.tsx`), so a cold first build without a backend still ships.

**Never** catch-and-return a job-less “success” sitemap in production.

**D. Alert if zero jobs**  
Treat a **ready** feed with `total === 0` (or empty items with claimed ready source) as a hard failure:

1. **Throw** (last good kept).
2. **Alert** via Resend using the same env pattern as crawl-health (`RESEND_API_KEY`, recipient, from), with **dedupe** (e.g. at most one alert per hour / per deploy id) so `revalidate=600` does not spam.
3. Prefer implementing the send helper in a small shared frontend util **or** a tiny backend “record sitemap anomaly” called from the frontend if Resend stays Lightsail-only — decide in build from where keys already exist (Vercel vs host). Recommendation: **backend records + Resend** if Vercel lacks Resend today; otherwise frontend Resend with the same redaction rules as `crawl_health` (never log key/body).

Wire into G8 daily mail later; T6-06 only needs a reliable human-visible alert.

### 2.2 Rejected alternatives

| Alternative | Why not |
|---|---|
| Only raise `MAX_PAGES` (e.g. 250) and keep `/api/search/query` | Still 250 calls, 55s budget, card payload waste, competes with visitor rate limit (T6-04); debt already asks for a light feed |
| Silent truncate at 5k | Hides growth; search engines never see the rest |
| Catch errors and return static-only (today) | Overwrites last good; SEO cliff |
| One giant `/sitemap.xml` with 25k URLs | Works under Google’s 50k limit but large responses and harder cache/partial failure; debt asks for an index ≤10k/file |
| Run 25k synthetic proof in the first build PR | Owner: proof later; current catalogue ~2.4k |

### 2.3 Safeguards

- No crawl, no jobs DB write, no reindex, no deploy-script edits.
- Feed is read-only; fields whitelisted (no descriptions).
- Do not change interactive discovery / home seed behaviour except shared helpers if extracted carefully.
- Do not edit `AGENTS.md` / `progress-ledger.md` in the build PR if Agent D is mid catch-up — ledger Done note can be a follow-up records commit or Agent D.

---

## 3. Test plan

### 3.1 Unit / CI (first build PR)

1. **Feed client:** pages/chunks compose to `total`; incomplete → throw; warming / 503 → throw or retry policy as designed; empty ready → throw + alert hook invoked once.
2. **Sitemap generators:** static+landings id `0`; job ids chunked at 10k; URL shape matches `jobPath`; `generateSitemaps` count = `1 + ceil(jobCount/10000)`.
3. **Last good:** production path throws on feed failure (update `siteSearchFiles.test.ts` — replace “thin sitemap on failure” with “throws / does not return success without jobs”).
4. **Alert:** mock Resend or backend notifier; missing env → log only (mirror crawl-health); dedupe covered.
5. **Regression:** discovery `loadOpenJobs` tests unchanged unless `MAX_PAGES` / callers change; sitemap still requests discovery-grade data (not interactive home).

### 3.2 Preview / live (after merge approval — no production writes)

- Preview or www: `/sitemap.xml` is an **index**; child sitemaps list current open jobs; spot-check a few `/jobs/…` URLs.
- Optional: force a failed feed in a **preview** env and confirm previous good response remains (or document Vercel ISR behaviour if only unit-proven).

### 3.3 Synthetic 25k proof (**later**, not this build)

Describe only; do not run against production:

| Step | What |
|---|---|
| Fixture | In-memory or test double catalogue of **25,000** fake open jobs (`id`, `title`, `last_seen_at`) — aligns with G4 “synthetic scale test” |
| Assert | Feed returns all 25k across few pages; sitemap index has **3** job children (10k+10k+5k) + static; every id appears exactly once |
| Perf | Feed wall time and sitemap rebuild under `maxDuration` / timeout budget; memory note for index (T6-21 / G4) |
| Failure drill | Mid-feed error → throw; zero-total → throw + alert mock |
| Gate | Record result in ledger / resource budget when capacity work runs; marketing 10k/25k gates stay separate (D-2) |

---

## 4. Risks

| Risk | Mitigation |
|---|---|
| First deploy with no prior sitemap cache + backend down | Soft-fail only at **build**/dev; production request throws (may 500 once) — same trade-off as home |
| `generateSitemaps` URL change surprises GSC/Bing | Keep `/sitemap.xml` as index; resubmit only if console shows error after live check |
| Alert spam every 10 minutes | Dedupe window; alert on zero/ready-empty and hard failures, not every landing miss |
| Feed bypasses rate limit / abuse | Same trusted-edge posture as other public GETs; large page size but tiny rows; optional separate limiter later with T6-04 |
| Title/slug drift vs job page | Same `jobPath` helper; job pages already accept slug mismatch if UUID parses |
| Overlap with T6-09 (search ok-zero / build bake) | T6-06 owns sitemap last-good + zero alert; T6-09 can reuse patterns afterward |
| File collision with parallel agents | Build branch touches `apps/frontend` sitemap + loader (+ small backend feed). Avoid `AGENTS.md` / ledger; coordinate if another agent edits `search.py` / `public_search_index.py` |

---

## 5. Recommended PR shape / slices

**Recommend one build PR** (low regression risk per debt table; coherent behaviour):

| Slice | Contents |
|---|---|
| **Docs (this)** | Plan file only on `docs/t6-06-sitemap-plan` — merge when owner approves the plan, or land with the build PR if preferred |
| **Build PR 1** | Backend light feed + frontend `generateSitemaps` / chunked job sitemaps + throw-for-last-good + zero alert + unit tests |
| **Later (separate)** | 25k synthetic proof + G8 sitemap size in daily mail; any T6-04 separate bucket for sitemap traffic |

If review wants a smaller first ship: **PR1a** last-good throw + zero alert on the **existing** loader (still capped at 5k — emergency SEO safety only); **PR1b** feed + index. Prefer **not** shipping 1a alone for long: the 5k cliff remains.

**Build branch name (when approved):** `td/t6-06-sitemap` from up-to-date `origin/main`.

---

## 6. Owner approval

Exact phrase to approve this plan (investigate + design only; authorises the follow-on build chat to implement PR 1 as above, still with the usual merge approval naming the head):

**Approve the T6-06 sitemap plan**

Does **not** approve: merge of a build PR, production crawl/reindex, Lightsail deploy-script changes, or running the 25k synthetic proof.

---

## 7. Path of this plan file

`docs/architecture/t6-06-sitemap-plan.md`  
Worktree: `c:\Users\DELL\Documents\AidJobs App\AidJobsGit-t6-06-sitemap-plan`  
Branch: `docs/t6-06-sitemap-plan` @ `523bc70f`
