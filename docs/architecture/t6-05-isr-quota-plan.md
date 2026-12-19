# T6-05 follow-up — ISR / Hobby write quota

**Status:** **Done** (build #598, squash `b8144d98`, 19 December 2026). Plan approved and built. **12h/48h after-measure still due.**

**Scope:** P0 ops. T6-05 already made public pages ISR (`generateStaticParams` + `revalidate = 600`, PR #532 / W-65). This step cuts Hobby **ISR Writes** so the team stays on D-12 Hobby. One build PR after approval.

**Evidence date:** 19 December 2026. Live tip when investigated: `28086e0d` (PR #594 T8-03 plan). Independent diagnosis is input only; this execution chat owns the plan.

**Hold:** PR **#595** (`d132a065`, T8-03) and PR **#596** (`48887138`, T2-08 PR1) stay unmerged.

**Out of scope (hard):**

- No crawl, reindex, EIN match, host deletes, or throwaway clones.
- No **T6-23** payload cleanup (duplicate home HTML / extra fetches).
- No **robots** tightening.
- No **Pro** upgrade (owner-only) and no **AWS** frontend move (D-12 / D-10).
- No **T1-01**. No **T2-09** public Remote UX.
- **20 Dec 2026** weekly backup + host temp deletes stay unapproved.
- Do not merge #595 or #596 as part of this step.

**Approve phrase (build):**

**Approve build T6-05 ISR quota (raise revalidate, catalogue revalidate hook, omit last_seen_at from cached HTML)**

**Stop rule:** if dashboard **ISR Writes ≥ 90% of 200K (180K)** before the **build** merge, stop and tell the control room. Pro upgrade is owner-only.

---

## 1. Why this exists

T6-05 (15 December 2026) cached job, landing, home, layout, About, and sitemap routes at **10 minutes**. That stopped per-visit origin renders. It also started durable ISR writes. Hobby includes **200,000 ISR write units / 30 days** (8 KB each). Unchanged output uses **no** write units; any byte change (including `last_seen_at` after a crawl that changed no job fields) stores a new copy.

On 14 December 2026 (before T6-05 cache landed) the same dashboard showed **ISR Writes 94K of 200K**. Five days later the rolling window is **156K**. Recent Production write rate is high enough that a sustained 12-hour sample would exceed the cap (see §2.1). Raising the window and stopping twitchy HTML is the Hobby-safe fix. Pro is not this PR.

---

## 2. Current state (investigate)

### 2.1 Dashboard (read-only, 19 December 2026)

Team `aidjobs-projects`, Usage **Last 30 Days** (Nov 19 10:30 – Dec 19):

| Meter | Value | Hobby included | Share |
| --- | --- | --- | --- |
| **ISR Writes** | **156K** | **200K** | **78%** (under the 90% / 180K stop) |
| ISR Reads | 514K | 1M | 51% |
| Fast Origin Transfer | 6.44 GB | 10 GB | 64% |
| Function Invocations | 139K | 1M | 14% |
| Fluid Active CPU | 2h 37m | 4h | ~65% |
| CDN Requests | 155K | 1M | 16% |
| Fast Data Transfer | 3.11 GB | 100 GB | 3% |

**Before figure for later comparison: ISR Writes 156K / 200K (78%), window ending 19 December 2026 ~10:30 UTC.**

Production Observability → ISR, **Last 12 hours** (same day, earlier in this investigate):

| | |
| --- | --- |
| Write Units | **6.1K** |
| Read Units | **2K** |

Route table (Reads / Writes / Unique paths):

| Route | Reads | Writes | Unique paths |
| --- | --- | --- | --- |
| `/jobs/[slugId]` | 163 | **2K** | **804** |
| `/` | 66 | 0 | 1 |
| `/hubs/[slug]` | 16 | 32 | 1 |
| `/about` | 13 | 8 | 1 |
| `/country/[slug]` | 3 | 76 | 34 |
| `/org/[slug]` | 1 | 48 | 21 |
| `/role/[slug]` | 1 | 10 | 4 |
| `/sitemap-index.xml` | 1 | 1 | 1 |

Job pages dominate writes (804 distinct job URLs in 12 hours). Home wrote **0** units in that window.

**Rate warning (not a stop):** 6.1K write units / 12 h ≈ **12.2K / day**. Remaining to 90% is **24K** (~2 days at that rate). Remaining to 200K is **44K** (~3.5 days). 6.1K × 60 ≈ **366K / 30 days** if that 12 h rate held. The rolling 30-day figure is still 156K, so the stop rule is not met **now**. Re-read the dashboard immediately before any build merge.

14 Dec → 19 Dec: writes **94K → 156K** (+62K in ~5 days) after ISR started working.

### 2.2 Every public `revalidate` today

All of these export the literal **`600`** (10 minutes):

| File | Role |
| --- | --- |
| `apps/frontend/app/(site)/layout.tsx` | Site layout; loads catalogue stats for JSON-LD |
| `apps/frontend/app/(site)/page.tsx` | Home; ISR seed + SEO list |
| `apps/frontend/app/(site)/about/page.tsx` | About stats |
| `apps/frontend/app/(site)/jobs/[slugId]/page.tsx` | Job leaf |
| `apps/frontend/app/(site)/{country,state,org,hubs,sector,role,function}/[slug]/page.tsx` | Seven landing kinds |
| `apps/frontend/app/sitemap.ts` | Sitemap children + `generateSitemaps` |
| `apps/frontend/app/sitemap-index.xml/route.ts` | Index; also `Cache-Control: s-maxage=600` |

Already **3600**: `apps/frontend/app/llms.txt/route.ts` (leave).

`apps/frontend/lib/site/landings.ts` `loadLanding` sets `next: { revalidate: 600 }` on the real `fetch`. That **lowers** the landing route even if the page export is raised. `loadLandingsCatalog` (sitemap id 0) has **no** `next.revalidate`.

Next.js rule (no Cache Components in this app): **the lowest `revalidate` on the layout, the page, and any `fetch` `next.revalidate` sets the route**. Leaving layout or landing fetch at 600 would cancel a 6 h page raise. Segment values must be **statically analyzable literals** (`21600`, not `6 * 3600`).

`generateStaticParams` empty lists stay (T6-05). Privacy has no `revalidate` (static).

### 2.3 Why writes keep happening at 10 minutes

1. **Time-based ISR** regenerates a visited path after 600 s. Job URLs are crawled widely (804 paths / 12 h).
2. **`last_seen_at` changes on observe-only crawls** even when title, org, apply URL, and deadline do not. Catalogue rebuild still runs: change gap **5 min** (`CHANGE_GAP_S`), idle / observe-only gap **1 h** (`IDLE_GAP_S`) in `apps/backend/app/catalogue_rebuild.py`.
3. **Cached HTML / seed still carry `last_seen_at`:**
   - Home: `searchDiscoveryPage` → `toRawJob` → `InitialJobsSeed` JSON and client props (`page.tsx`). `PublicSite` `Freshness` reads it after hydrate; the **seed** is in the ISR payload.
   - Landings: `mapLandingJob` keeps `last_seen_at`; `LandingPageView` does **not** render it, but the RSC/HTML props still change.
   - Job page: `loadPublicJob` / `mapJob` keep `last_seen_at`; `JobPageView` does **not** render it; JSON-LD does not use it; the page props still change.
   - Closing-soon seed on home uses the same card shape.
4. **Sitemap `lastModified`** is built from `last_seen_at` (`sitemap.ts`). User: sitemap lastModified **may stay**.
5. There is **no** `revalidatePath` / `revalidateTag` and **no** frontend revalidate route. Freshness is time-based only.

Vercel: regeneration can run even when output is unchanged; **unchanged output uses no ISR Write units**. Omitting twitchy fields is as important as raising the TTL.

### 2.4 T6-02 (must keep)

On backend failure, production **throws** so Next keeps the last good page. Do not render a cacheable 200 “unavailable” page.

Keep:

- Job page + `generateMetadata`: throw on `kind === 'error'` (`jobs/[slugId]/page.tsx`).
- Landing page + metadata: throw on error (`landingRoute.tsx`).
- Home: throw in production (`page.tsx`).
- Sitemap / index: throw in production; last good sitemap stays (`sitemap.ts`, T6-06).
- Tests: `landing-cache-errors.test.tsx`, job-page gone/error tests, sitemap throw tests.

Soft-fail stays limited to `next build` / `next dev`.

### 2.5 Catalogue rebuild (hook point)

Successful pass: `_rebuild_pass_keep_previous_on_error` then log `pass done: … (ok=…)`. Failed pass keeps previous landings/index and retries. Startup pass: `run_startup_pass`. Crawls call `schedule_catalogue_rebuild` — **the hook must not crawl**.

Passes can be as often as every **5 minutes** after real job changes, or hourly after observe-only crawls. Invalidating **every** `/jobs/…` URL on each pass would multiply writes (thousands of paths). The hook must refresh **catalogue surfaces**, not the job-leaf set.

---

## 3. Recommended build (one PR)

### 3.1 Raise time-based revalidate

Use **numeric literals** on every segment export and on landing `fetch`.

| Surface | Today | **Recommend** | Why |
| --- | --- | --- | --- |
| `(site)/layout.tsx` | 600 | **21600** (6 h) | Lowest layout value otherwise caps every site page |
| Job leaf | 600 | **21600** | 804 unique paths / 12 h; 10 min is the write driver |
| Seven landing kinds | 600 | **21600** | Same layout; crawlers hit country/org/role |
| `loadLanding` fetch `next.revalidate` | 600 | **21600** | Fetch TTL otherwise pulls the landing route back to 10 min |
| Home | 600 | **21600** | One path; still raise so layout/home stay aligned. Client list still live-fetches after boot |
| About | 600 | **21600** | Same layout |
| `sitemap.ts` | 600 | **3600** (1 h) | Close to catalogue **idle** cycle (`IDLE_GAP_S`); not 5 min (that would keep sitemap writes high) |
| `sitemap-index.xml` | 600 + `s-maxage=600` | **3600** + `s-maxage=3600` | Index and children stay in step |
| `llms.txt` | 3600 | **3600** (unchanged) | Already on the catalogue-hour scale |

**Not 24 h as the first setting.** 24 h is the fallback if the after-measure still trends over the cap: job close / apply-URL changes would sit a day on the leaf. 6 h plus the hook on catalogue pages is the recommendation.

**Fallback (same constant, later PR, own approve):** job + landing + layout **86400** if 48 h after this build the 12 h write units are still on a path to ≥180K.

Add a source test that every listed public route exports the new literal, and that no `(site)` page or the site layout still exports `600`. Keep the existing `generateStaticParams` test.

### 3.2 On-demand revalidate after a successful catalogue rebuild

Named hook (backend): **`notify_frontend_catalogue_revalidate`**.

Named route (frontend): **`POST /api/internal/revalidate-catalogue`**.

Named secret: **`AIDJOBS_REVALIDATE_SECRET`** on **Vercel** (frontend) and **Lightsail** host `.env` (backend). Never commit the value. Check presence with `node scripts/env_check.mjs AIDJOBS_REVALIDATE_SECRET` (length only). Frontend origin for the backend call: **`AIDJOBS_FRONTEND_ORIGIN`** default `https://www.aidjobs.co` (not a secret).

**When the backend calls it**

- After a catalogue pass whose result is **not** `False` (success). Includes startup success.
- **Only if that pass served at least one `changed=True` request**, plus the startup pass. Observe-only / idle passes **skip** the hook (`last_seen_at` churn; HTML no longer depends on it).
- **Never** on a failed pass (last good catalogue and last good ISR stay).
- **Never** starts a crawl, reindex, or sitemap regeneration job of its own.
- HTTP timeout a few seconds. Failure **logs and continues**; catalogue success must not depend on Vercel.
- If the secret or origin is unset, log once and skip (safe deploy order: ship code, then set env).

**What the frontend route does**

- Constant-time compare of header `x-aidjobs-revalidate-secret`. Missing/wrong → **401**. No body secret. Not linked from the site. Not in `PUBLIC_ROUTES` (that list is the **backend** public surface).
- `revalidateTag('catalogue', 'max')` (Next 16) **or** the equivalent `revalidateTag('catalogue')` if the installed Next types require one argument — pin to whatever `next@16.4.6` accepts.
- Also `revalidatePath('/')` and `revalidatePath('/about')`.
- `revalidatePath('/sitemap.xml')` and `revalidatePath('/sitemap-index.xml')` and the rewrite target as needed so the index and children refresh.
- Tag catalogue **fetches** used by home, layout stats, About, landings, and sitemap loaders: `next: { tags: ['catalogue'], revalidate: <same TTL as the route> }`.
- **Forbidden:** `revalidatePath('/', 'layout')` — that invalidates **every** route under the site layout, including thousands of job leaves.
- **Forbidden:** looping `revalidatePath` over job IDs or sitemap job URLs.
- Job leaves stay on the **6 h** clock. A closed job can remain on its leaf until that window (or the next visit after it). Catalogue lists (home, landings, sitemap) refresh after a **changed** rebuild.

This route is a **security boundary** (secret + cache invalidation). The build gets an **independent review**.

Tests: 401 without secret; 200 with secret calls tag/path helpers and does **not** call job paths; backend hook skipped on failed pass, skipped on idle-only pass, called on changed success; hook failure does not fail the pass.

### 3.3 Omit twitchy `last_seen_at` from cached HTML / seed

Keep `last_seen_at` on **live browser** discovery/search responses so `PublicSite` Freshness still works after boot.

Strip it from **ISR-cached** output:

| Cached output | Change |
| --- | --- |
| Home `InitialJobsSeed` + closing-soon seed + SEO list props | Omit `last_seen_at` on each card written into the ISR HTML |
| Landing `LandingPageView` / JSON-LD input | Omit `last_seen_at` on job cards passed into the cached page (the view does not render it) |
| Job page props to `JobPageView` | Omit `last_seen_at` (the view and JSON-LD do not use it) |
| Sitemap `lastModified` | **Keep** `last_seen_at` (allowed) |

Do **not** strip `last_seen_at` from backend public JSON in this PR (client freshness and sitemap still need it). Do **not** start T6-23 seed-dedup.

Accept: first HTML paint on home will not show “Checked on the … site today” until the client list loads. Stale/old warnings appear after that fetch. That is the right trade for write units.

Tests: seed JSON / landing fixture HTML does not contain `last_seen_at`; sitemap fixture still emits `lastmod`; client `toRawJob` still maps `last_seen_at`.

### 3.4 Keep T6-02

No change to throw-on-error behaviour. Re-run the existing landing/job/home/sitemap error tests. A failed on-demand revalidate must also leave the last good page (Next already keeps last good on revalidation error).

### 3.5 Env / deploy order (build, after approval)

1. Merge frontend+backend code (Lightsail deploys because backend paths change).
2. Set `AIDJOBS_REVALIDATE_SECRET` on Vercel **and** Lightsail (owner or agent with vault; never print). Set `AIDJOBS_FRONTEND_ORIGIN` on Lightsail if the default host is wrong.
3. Confirm hook skip-if-unset until both sides have the secret, then one successful **changed** catalogue pass logs a revalidate attempt. **Do not crawl to force that pass.** Wait for the ordinary schedule, or the owner may approve a later pass observation from logs only.
4. Live headers: job/landing `s-maxage=21600` (or equivalent); sitemap `s-maxage=3600`. HIT still present. T6-02 throw still covered by tests.

No production crawl, no search reindex, no EIN apply.

---

## 4. Out of the first PR

| Item | Why deferred |
| --- | --- |
| T6-23 payload cleanup | Separate P1; home still embeds the first page; do not mix |
| Robots tightening | Separate ops/SEO; not required to cut writes |
| Pro upgrade | Owner-only; D-12 stay Hobby until ~14 Feb 2027 unless the stop rule fires |
| AWS frontend move | D-10 / D-12 later |
| 24 h TTL | Fallback after measure, own approve |
| Strip `last_seen_at` from sitemap lastmod | User allowed lastmod to stay |
| Invalidate every job URL after rebuild | Would raise writes |
| T6-25 usage-alert product work | Not this PR; dashboard read is the measure |

---

## 5. Measure

**Before (this investigate):** ISR Writes **156K / 200K**, 19 December 2026 Last 30 Days; 12 h Production write units **6.1K**; `/jobs/[slugId]` **2K** writes / **804** unique paths.

**After the build merge** (same two screens, read-only):

1. Immediately: live `Cache-Control` / `s-maxage` on one job URL, `/country/us`, `/`, `/sitemap.xml`.
2. After **12 hours**: Observability ISR write units and job-route writes vs 6.1K / 2K.
3. After **48 hours**: Usage Last 30 Days ISR Writes vs 156K. Success: 12 h write units **materially below 6.1K**, and the 30-day writes **not climbing** toward 180K.
4. If at any time before merge **ISR Writes ≥ 180K**, **stop** and tell the control room.

Record the after numbers in the next docs PR, not a PR of their own.

---

## 6. Sequence after this plan PR

1. Owner: **Approve build T6-05 ISR quota (raise revalidate, catalogue revalidate hook, omit last_seen_at from cached HTML)**
2. Re-read ISR Writes. If **≥ 180K**, stop (control room; Pro is owner-only).
3. Execution chat: branch from then-current `origin/main` (abort if tip drifted). Implement §3. CI green. Independent review (secret hook). Fix findings.
4. Owner: merge approval naming the exact head SHA (backend path → Lightsail). Confirm #595 and #596 still held unless separately approved.
5. Live check §3.5 / §5. Ledger / TD status in the next docs PR.

---

## 7. Plan PR (this document)

- Docs-only. Worktree `AidJobsGit-t6-05-plan` / branch `docs/t6-05-isr-quota-plan`.
- CI green; **STOP — no merge** of this plan PR until the owner asks.
- No code changes in the plan PR.
- #595 and #596 stay open and unmerged.

---

## 8. Record (after #598)

- **Landed:** PR #598 squash `b8144d98` at approved head `17244fff`. Public `revalidate` **21600** (6 h); sitemap / index **3600**; catalogue tag + `POST /api/internal/revalidate-catalogue`; twitchy `last_seen_at` omitted from cached HTML/seed. Secret set on Vercel and Lightsail (never printed).
- **Evidence (live at `b8144d98`):** job and `/country/us` prerender + HIT (Vercel HTML `Cache-Control: public, max-age=0, must-revalidate`); `/sitemap.xml` `s-maxage=3600`; home and search query 200. Re-check 20 Dec 2026 ~00:58 IST: sitemap still `s-maxage=3600` HIT; `/country/us` prerender HIT; unsigned hook POST **401**.
- **Before measure:** ISR Writes **156K / 200K** (19 Dec Last 30 Days); 12 h write units **6.1K**. Merge-day re-read stayed under the 180K stop.
- **Leftover:** 12 h Observability write units and 48 h Last-30-Days ISR Writes vs 156K / 6.1K. 24 h TTL remains a later fallback, own approve. T6-23 / robots / Pro not in this PR.
