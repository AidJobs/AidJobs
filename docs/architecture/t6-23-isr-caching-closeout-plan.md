# T6-23 — ISR / caching close-out

**Status:** Plan only. Investigate finished 20 December 2026. **STOP — no build, no merge of this plan PR until the owner approves.**

**Scope:** Finish the remaining Vercel ISR / Hobby write-quota work and T6-23 public-surface cleanup **before** T2-09 and other product work. One production PR after approval, because each production deploy cold-starts ISR.

**Evidence date:** 20 December 2026. Live tip when investigated: `cd540fef` (PR #600 T2-08 PR2). Healthz `git_sha` `cd540fef`. Handover docs still name `2424b7e7`; that lag is known. Do **not** spend a docs-only production deploy on ledger catch-up during this close-out.

**Hold:** Open PRs **#464**, **#96**, **#22** stay untouched. Existing plan/build worktrees and leftover branches stay unused.

**Owner decisions already made for this close-out:**

- Finish caching / quota before T2-09 and other product work.
- Keep Google, Bing, and aggressive AI crawlers welcome. Do not tighten robots. Keep Bytespider blocked (UX-08 item 6).
- Stay on Vercel Hobby (D-12) unless ISR Writes ≥ 180K. No new Vercel account. No Pro. No AWS frontend move.
- Do not crawl production, write the jobs database, reindex search, or print secrets.
- One merge at a time. Prefer as few production deploys as quality allows.

**Out of scope (hard):** robots tightening; Bytespider change; Pro; AWS; new Vercel account; T2-09 UI; T1-01; crawl; reindex; jobs writes; host deletes; D-14 docs-only CI lane unless the owner later asks.

**Approve phrase (plan):**

**Approve plan T6-23 ISR caching close-out (share and cache job and landing fetches, keep job leaves off the catalogue tag, one crawlable home job list, keep 6 h TTL, hold docs-only merges)**

**Stop rule:** if dashboard **ISR Writes ≥ 90% of 200K (180K)** before the **build** merge, stop and tell the control room. Pro upgrade is owner-only.

---

## 1. Evidence: live leftover defects

### 1.1 Dashboard (control room, 20 December 2026 ~12:38 IST)

| Meter | Value | Note |
| --- | --- | --- |
| Last 30 Days ISR Writes | **163K / 200K** | Was 156K on 19 Dec. Stop rule remains **180K**. |
| Production Observability ISR, last 12 hours | Write Units **6.1K** | Same as before #598. |
| `/jobs/[slugId]` | **1.7K** writes / **762** unique paths | Job leaves still dominate. |
| 12 h success test | **Failed** | Write units were not materially below 6.1K. |

48 h Last-30-Days measure is still due ~00:04 IST **22 December 2026**. Record it later. Do not wait for it before this plan.

#598 is live: page `revalidate` **21600**, sitemap **3600**, catalogue hook, `last_seen_at` omitted from cached HTML. Raising the TTL alone did not cut 12 h write units.

**Working diagnosis (source + live, not a dashboard re-read):**

1. Job URLs are crawled widely (762 unique paths / 12 h). A 6 h clock can still rewrite a visited leaf about twice in 12 h when the HTML bytes change.
2. Every `(site)` page, including `/jobs/…`, still runs the shared layout, which awaits a **catalogue-tagged** stats fetch. T6-05 forbade `revalidatePath('/', 'layout')` and job-leaf loops so job leaves would stay on the 6 h clock. The layout fetch re-couples those leaves to catalogue-tag invalidation after a changed rebuild.
3. `loadPublicJob` is still an uncached server fetch. Metadata and the page both call it. Uncached origin work does not itself spend ISR write units; changed HTML does. Layout JSON-LD counts and job payload fields can still change the stored page.
4. Production deploys, including docs-only merges, cold-start ISR. #599 and #600 both reached Vercel.

### 1.2 Job leaf — duplicate fetch, uncached `loadPublicJob`

`apps/frontend/app/(site)/jobs/[slugId]/page.tsx`:

- Line 13: `export const revalidate = 21600;`
- Lines 30–36: `loadForParams` calls `loadPublicJob`.
- Lines 40–42: `generateMetadata` calls `loadForParams`.
- Lines 82–84: the page calls `loadForParams` again.
- No React `cache()` on the loader (`page.tsx` imports only `ReactElement` from `react`).
- Lines 55–57 and 88–90: T6-02 throw on backend error.
- Lines 86–87: missing / gone → `notFound()` (HTTP 404).
- Lines 92–95: slug mismatch → `permanentRedirect`.
- Lines 98–103: JobPosting JSON-LD for an open job.
- Line 97: `omitCachedLastSeenAt` on view props.

`apps/frontend/lib/site/loadPublicJob.ts` lines 106–108: fetch options are only `signal` and `headers`. No `next.revalidate`, no catalogue tag. Next 16 default fetch cache is uncached unless opted in (`package.json` `next` `^16.4.6`; `next.config.js` does not enable Cache Components).

Browser callers must stay live: `apps/frontend/components/site/PublicSite.tsx` lines 1325 and 1364 call `loadPublicJob(..., { origin: '' })` from a `'use client'` module.

Live sample job HTML (20 Dec): 200, `X-Vercel-Cache: STALE`, JobPosting present, `last_seen_at` absent.

### 1.3 Landings — fetch already cached; metadata and page still share no `cache()`

`apps/frontend/lib/site/landingRoute.tsx`:

- Lines 27–32: `loadFor` → `loadLanding`.
- Lines 35–37: metadata calls `loadFor`.
- Lines 78–80: page calls `loadFor` again.
- Lines 38–41 and 81–84: T6-02 throw on error; missing → `notFound()`.
- Lines 51 and 70–72: indexable = `SITE_INDEXABLE && landing.indexable`.
- Lines 86–89: `last_seen_at` omitted from cached landing + jobs.

`apps/frontend/lib/site/landings.ts` lines 261–266: real `fetch` uses `catalogueNext(PAGE_REVALIDATE_S)` (`21600` + tag `catalogue`). Catalog/sitemap loader uses `catalogueNext(SITEMAP_REVALIDATE_S)` at line 235.

All seven landing kinds export `revalidate = 21600` (`country`, `state`, `org`, `hubs`, `sector`, `role`, `function` `[slug]/page.tsx` line 3).

Live `/country/us`: 200, `X-Vercel-Cache: STALE`.

### 1.4 Home, layout, stats

`apps/frontend/app/(site)/page.tsx`:

- Line 16: `revalidate = 21600`.
- Lines 35–59: two server `searchDiscoveryPage` calls (recommended+facets, closing-soon).
- Lines 80–95: PublicSite island + `seoJobList` + closing fallback + `InitialJobsScript` seed.
- Lines 69–72: production throw on error (T6-02).

`apps/frontend/components/site/InitialJobsSeoList.tsx` lines 55–67 and 80–83: crawlable `/jobs/…` links. Line 80: `data-nosnippet`.

`apps/frontend/components/site/PublicSite.tsx` lines 2173–2177: SEO list renders only while `showSeoIsland && load !== 'ready'`. After hydrate the island unmounts.

`apps/frontend/lib/site/useDiscoveryList.ts` lines 205–212: SSR cannot read the DOM seed, so the SEO list stays in the first HTML. Lines 347–366: after boot the client soft-revalidates one live page.

`apps/frontend/components/site/PublicSite.tsx` lines 537–549: interactive `JobRow` is a `div` with `role="button"`, not a `/jobs/…` link.

Live home, 20 Dec:

- Cached HTML: **160** `href="/jobs/…"` hits, **100** unique job URLs (SEO list + first closing-soon day), seed present, `last_seen_at` absent, `X-Vercel-Cache: HIT`.
- After JavaScript: **0** `/jobs/…` anchors; SEO node gone; 100 interactive rows remain as buttons.

T6-23 (`technical-debt-plan.md` line 310) still holds: home carries first-page jobs in the SEO HTML, the JSON seed, and the RSC payload of `seoJobList`; closing-soon adds a second crawlable subset.

`apps/frontend/app/(site)/layout.tsx`:

- Line 18: `revalidate = 21600`.
- Lines 63–64: every site page build calls `loadPublicCatalogStats()`.
- Lines 73–98: those counts go into Organization and WebSite JSON-LD.

`apps/frontend/lib/site/publicStats.ts` lines 36–48: stats use `searchDiscoveryPage` size 1 + facets. On the server that fetch is tagged (`discoverySearch.ts` lines 215–218: `catalogueNext(PAGE_REVALIDATE_S)` only when `fetchImpl === fetch && typeof window === 'undefined'`). Home seed uses size 100, so layout stats are a **second** discovery URL, not the same cached home fetch.

Server home / layout / About / llms discovery fetches are no longer uncached. Browser visits still make live uncached calls (soft revalidate, closing meta, public job panel). Those browser calls stay live.

### 1.5 Hide until JavaScript; 16 px search input

`apps/frontend/components/site/SiteRootClient.tsx` lines 100 and 191–203: SSR `#aj-root` starts `data-boot="pending"`.

`apps/frontend/components/site/site.css` lines 96–105: pending boot sets `.aj-zoom { visibility: hidden }` and keeps `#aidjobs-initial-jobs-seo` visible. Fail-open animation at 4 s (lines 108+; `homepageBootContract.test.ts` locks the hide).

`apps/frontend/components/site/SiteSettingsScript.tsx` line 27: the head script also sets `data-boot='pending'` when JS runs.

T6-23 “whole page hidden until JavaScript” is still true for the chrome. The SEO list is the exception. After hydrate that list unmounts, so a JS crawler then sees buttons and no `/jobs/…` anchors.

Search input is still **13 px**, not 16 px:

- `Composer.tsx` lines 438–440: `<textarea className="aj-composer-input">`.
- `site.css` lines 396–397: `.aj-composer-input { font-size: 13px; }`.
- `site.css` lines 295–296: `.aj-input { font-size: 13px; }` (phone media query raises `.aj-input` to 16 px at lines 1205–1208; composer stays 13 px).
- Live computed composer size on `/`: **13px**.
- Viewport (`layout.tsx` lines 54–58) does not lock scale, so iOS still zooms focused fields under 16 px.

Raising the composer / filter inputs to 16 px does not change crawlable job links.

### 1.6 Cache plumbing that must stay

`apps/frontend/lib/site/catalogueCache.ts` line 1: **“Job leaves stay untagged.”** Tag `catalogue`. Page TTL 21600. Sitemap TTL 3600.

Public `revalidate` exports (literals):

| Window | Files |
| --- | --- |
| 21600 | `(site)/layout.tsx:18`, `page.tsx:16`, `about/page.tsx:7`, `jobs/[slugId]/page.tsx:13`, seven landing `[slug]/page.tsx:3` |
| 3600 | `sitemap.ts:15`, `sitemap-index.xml/route.ts:5`, `llms.txt/route.ts:4` |

Tagged fetches today: `discoverySearch.ts:216-218`, `landings.ts:235` and `:266`, `loadSitemapJobs.ts:149`.

`loadPublicJob` is the main uncached **server** fetch left on public HTML.

`apps/frontend/app/api/internal/revalidate-catalogue/route.ts`:

- Lines 25–29: 401 without a matching secret.
- Lines 32–35: `revalidateTag('catalogue', 'max')` and paths `/`, `/about`, `/sitemap.xml`, `/sitemap-index.xml`.
- Line 9 comment and tests: never `revalidatePath('/', 'layout')`, never job leaves.

`apps/backend/app/catalogue_revalidate.py`: skip if secret/origin unset; 5 s timeout; never raises.

`apps/backend/app/catalogue_rebuild.py` lines 159–167: idle / observe-only passes skip the hook. Lines 249–255: successful startup notifies.

`apps/frontend/app/sitemap.ts` lines 90–93 and 120–123: `lastModified` still uses `last_seen_at`. Keep that.

`apps/frontend/app/api/search/[...path]/route.ts` line 9: `dynamic = 'force-dynamic'`. Leave it.

Live unsigned `POST /api/internal/revalidate-catalogue`: 401 (checked in this investigate’s live reads).

### 1.7 SEO / deploy leftovers (no robots change)

`apps/frontend/app/robots.ts` lines 13–17 and live `https://www.aidjobs.co/robots.txt`: Bytespider `Disallow: /`; `User-Agent: *` `Allow: /` with `/api/` and `/admin/` disallowed; sitemap advertised. Matches UX-08 item 6. **Do not change robots.**

`llms.txt` stays on 3600 and still loads catalogue stats.

Docs-only merge **does** create a Vercel production deploy: PR #599 changed only `AGENTS.md` and `docs/architecture/*`; merge `e0b6e642` commit status `Vercel` / `Deployment has completed`. `AGENTS.md` line 15: merging to `main` publishes the frontend on Vercel. No repo `vercel.json` ignore step. D-14 remains unused.

Handover tip lag (`current-state.md`, ledger **Now**) is known. Catch-up waits until after this close-out.

### 1.8 What #598 already fixed (keep)

- Page / landing / layout / home / About **21600**; sitemap **3600**.
- Catalogue tag on home, landing, sitemap, and server discovery fetches.
- Catalogue revalidate hook.
- `last_seen_at` omitted from cached HTML / seed; sitemap lastmod kept.
- T6-02 throw-on-error.

---

## 2. Recommended build: one production PR

**Recommend one production PR** after this plan is approved. Caching, T6-23 payload, layout-tag coupling, crawlable job links, boot hide, and 16 px input are one public-surface / caching change. Splitting them would spend extra production deploys and extra ISR cold starts.

Keep the later docs records (ledger, current-state, measure) for a **docs PR after** the 12 h / 48 h measure, and **hold that docs merge** until the close-out measure is recorded — or land the measure in the same later docs PR after the 48 h read. Do not merge a docs-only tip catch-up in the middle of the measure window.

This plan PR is docs-only and must **not** merge until the owner asks. Merging it would itself deploy Vercel.

**Do not** open the build branch until the owner uses the approve phrase in §12.

Build branch (after approval): new worktree from then-current `origin/main`. Do not reuse leftover trees.

---

## 3. T6-23 build contents

Do all of the following in the one production PR.

### 3.1 Share one job fetch and one landing fetch

- Wrap the job-page loader (`loadForParams` / server `loadPublicJob`) in React `cache()` so `generateMetadata` and the page share one result per request.
- Wrap landing `loadFor` / `loadLanding` the same way.
- Keep T6-02: error still throws in metadata and page. Missing / gone still 404. Slug redirect stays. JobPosting JSON-LD stays for open jobs. Landing indexable rules stay.

### 3.2 Cache those fetches (see §4)

Server `loadPublicJob` joins the Data Cache. Landing fetch stays cached as today.

### 3.3 One home HTML job list

- Keep **one** crawlable server-rendered HTML job list with `/jobs/…` links for the first discovery page.
- Keep the JSON seed for client boot (it is not an HTML job list).
- Stop shipping the first-page titles a third time as a separate SEO island that then disappears.
- After JavaScript, the interactive list must still expose `/jobs/…` links (JobRow title as a real link that still opens the side panel). Live home after hydrate currently has **zero** job anchors.
- Closing-soon may keep its own crawlable first-day links; that is a distinct panel, not a second copy of the full first page.
- Keep `last_seen_at` out of the cached seed / HTML.

### 3.4 Fewer uncached / extra home calls

- Derive homepage header counts from the home seed (`open_count` + org facets) so home does not need a second size-1 stats fetch.
- Stop calling `loadPublicCatalogStats` from the shared `(site)` layout. Keep stats on About and `llms.txt`, and on home via the seed.
- That also takes the catalogue-tagged stats fetch off job leaves, so those leaves stay on the 6 h clock (T6-05 rule).
- Browser discovery and browser `loadPublicJob` stay live / uncached.

### 3.5 Stop hiding the page until JavaScript

Still true (`site.css` lines 96–98; live boot starts `pending`). Remove `visibility: hidden` on `.aj-zoom` while `data-boot='pending'`. Keep the FOUC theme / settings script. Update `homepageBootContract.test.ts`, which currently locks the hide.

### 3.6 16 px search input

Still open (composer and `.aj-input` 13 px; live composer 13 px). Set `.aj-composer-input` and `.aj-input` to **16 px**. This does not change robots, JSON-LD, or job URLs.

---

## 4. Cache `loadPublicJob` on the server

**Rule:** same page TTL as job leaves; **job leaves stay untagged**.

- Server default `fetch`, `typeof window === 'undefined'`: set `next: { revalidate: 21600 }` (use `PAGE_REVALIDATE_S`; no `catalogue` tag).
- Do **not** tag job payloads `catalogue`. Tagging would let the catalogue hook stale every cached job fetch and spend the writes T6-05 refused to spend on leaf loops.
- `fetchImpl !== fetch` (tests): omit `next`, as landings already do.
- Browser callers (`PublicSite.tsx` lines 1325 and 1364, `origin: ''`): omit `next`. Live job panel / teaser stay uncached.
- Keep T6-02: HTTP 503 / malformed body still returns `kind: 'error'`; the page still throws so the last good HTML stays. Do not turn a backend failure into a cached 404.
- 404 → missing, 410 / gone lifecycle → gone, still map to `notFound()`.
- Keep `omitCachedLastSeenAt` on cached job view props.
- Optional: skip attaching visitor IP on **ISR** catalogue / job fetches so the Data Cache key does not fragment by crawler address. Browser / route-handler proxies keep the current edge headers. Live home is already HIT, so this is a hardening, not the first write-cut.

Landing fetches stay `catalogueNext(PAGE_REVALIDATE_S)`.

---

## 5. TTL recommendation

**Keep 6 h job and landing pages in this close-out.**

The investigate does **not** prove that 6 h cannot cut writes. #598 raised the clock, but leftover defects remain: uncached job fetch, duplicate metadata/page loads, layout stats on every leaf, docs/production cold starts, and home payload. Those must land and be measured **before** any 24 h raise.

**24 h stays a named fallback** after the post-build measure, with its own approve, because a closed job can otherwise look open for up to a day.

**Sitemap stays 1 h.** Sitemap `lastModified` stays (`sitemap.ts` lines 90–93 and 120–123).

Segment `revalidate` values stay numeric literals (`21600` / `3600`).

---

## 6. Deploy cache

**Hold docs-only merges during this close-out.** A docs-only merge still publishes Vercel production (#599 / `e0b6e642`). Each production deploy cold-starts ISR and spends write units filling unique job paths.

Do **not** implement D-14 unless the owner later asks for that lane.

Do **not** merge this plan PR as part of approving the plan. The owner’s plan approval starts the **build**. The plan PR merge is a separate later ask, after the measure window if needed.

Hold the known ledger / `current-state.md` tip catch-up until after the close-out measure.

---

## 7. SEO guardrails

Keep all of these:

- Robots unchanged (`robots.ts`; live robots.txt). AI crawlers stay allowed. Bytespider stays blocked.
- Home HTML keeps crawlable `/jobs/…` links. After this build those links must also remain after JavaScript.
- JobPosting JSON-LD stays on open job pages.
- T6-02 throw-on-error stays for job, landing, home, and sitemap.
- Landing indexable rules stay.
- Sitemap lastmod stays.
- Search proxy stays `force-dynamic`.
- Do not add `data-nosnippet` to the one remaining home job list if that list is the crawlable body. Today’s SEO island uses `data-nosnippet` (`InitialJobsSeoList.tsx` line 80); the replacement list should be snippet-eligible.

---

## 8. Tests that must fail on old code and pass on the new code

Show each new test failing on current `main` (`cd540fef` or then-current tip) and passing on the build.

1. **Job fetch cache:** server `loadPublicJob` with default `fetch` passes `next.revalidate === 21600` and **no** `catalogue` tag. Mock `fetchImpl` omits `next`. With `window` defined, `next` is omitted.
2. **Shared job load:** a request-level spy / `cache()` test shows metadata + page share one `loadPublicJob` result. Today both call `loadForParams` with no `cache()`.
3. **Shared landing load:** metadata + page share one `loadLanding` result. Landing fetch still uses `catalogueNext(PAGE_REVALIDATE_S)`.
4. **T6-02 unchanged:** existing job / landing / home / sitemap error tests still throw; 503 still maps to `error`, never `missing` (`loadPublicJob.test.ts`).
5. **Layout stats:** `(site)/layout.tsx` no longer calls `loadPublicCatalogStats`. About and `llms.txt` still may. Home header counts come from the seed.
6. **Home list once:** home source / HTML fixture contains one first-page `/jobs/…` list; `PublicSite` no longer unmounts every job anchor after ready. Interactive row fixture includes `href` `/jobs/…`.
7. **Boot visible:** `site.css` no longer sets `.aj-zoom { visibility: hidden }` for `data-boot='pending'`. Update the contract test that currently requires the hide.
8. **16 px input:** `.aj-composer-input` and `.aj-input` are `font-size: 16px`.
9. **Hook unchanged:** 401 without secret; tag + four paths; never `revalidatePath('/', 'layout')`; never `/jobs/` (`revalidateCatalogueRoute.test.ts`).
10. **Windows unchanged:** existing `revalidateWindows.test.ts` still expects 21600 / 3600.
11. **Robots unchanged:** source still Bytespider disallow + `*` allow. No robots tightening.

Re-run T6-02 and homepage boot tests after the CSS / list edits.

---

## 9. Independent review

This is public-surface / caching work (ledger: public surface always gets an independent review). After the build PR is green, a separate read-only reviewer in an isolated clone reviews it **before merge**. Fix findings. Re-review only if fixes change logic.

This plan PR is docs-only; the ledger does not require an independent review for docs-only PRs. The **build** does.

---

## 10. After-build measure

Re-read ISR Writes immediately before the build merge. If **≥ 180K**, stop.

After the build merge, same two screens, read-only:

1. **Immediately:** live job / landing / home still prerender HIT or STALE; robots.txt unchanged; home HTML still has `/jobs/…` links; unsigned revalidate POST still 401.
2. **After 12 hours:** Observability write units vs **6.1K**; `/jobs/[slugId]` writes vs **1.7K** / **762** unique paths.
3. **After 48 hours:** Last 30 Days ISR Writes vs **163K**. The leftover T6-05 48 h read due ~00:04 IST 22 December 2026 is still recorded even if this build has not merged by then.

**Success:** 12 h write units **materially down** from 6.1K, and 30-day writes **not climbing** toward 180K.

If the 12 h / 48 h measure fails after T6-23 and the cached job fetch, then propose the named **24 h** fallback as its own plan. Do not raise TTL in this close-out.

Record after-numbers in the next docs PR, not a PR of their own, and hold that merge until the close-out says a docs deploy is safe.

---

## 11. Out of scope

- Robots tightening; any Bytespider change.
- Vercel Pro; AWS frontend move; new Vercel account.
- T2-09 visible UI / `work_modality` backfill.
- T1-01.
- Production crawl; search reindex; jobs database writes; host deletes.
- D-14 implementation.
- Ledger / current-state tip catch-up during this close-out.
- 24 h TTL (fallback only, later approve).
- Invalidating every job URL after a catalogue rebuild.
- Changing sitemap `lastModified`.

---

## 12. Exact owner approve-plan phrase

**Approve plan T6-23 ISR caching close-out (share and cache job and landing fetches, keep job leaves off the catalogue tag, one crawlable home job list, keep 6 h TTL, hold docs-only merges)**

Approving that phrase covers building the one production PR in §2–§8, the independent review, and review fixes. It does **not** cover merging the build, merging this plan PR, raising TTL to 24 h, or starting T2-09.

---

## Sequence after this plan PR

1. **STOP.** Do not merge this plan PR. Do not start the build.
2. Owner uses the §12 phrase when ready.
3. Re-read ISR Writes. If ≥ 180K, stop.
4. Execution chat: new worktree from then-current `origin/main`. One production PR. CI green. Independent review. Fix findings.
5. Owner merge approval names the exact head SHA.
6. Live check §10. 12 h and 48 h measure. Ledger / current-state in a later docs PR, held until a docs deploy will not spoil the measure.
