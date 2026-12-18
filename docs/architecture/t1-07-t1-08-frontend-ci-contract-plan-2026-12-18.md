# T1-07 + T1-08 — Frontend CI gates + public contract goldens (investigate + plan)

**Date:** 18 December 2026  
**Scope:** Investigate + plan only. No build PR in this chat. No production writes / crawl / reindex / Lightsail changes. Do not edit `AGENTS.md` / `progress-ledger.md` (control room / Agent D).  
**Live tip at investigate:** `523bc70f` (PR #564 Gate 8 FK).  
**Debt rows:** `technical-debt-plan.md` T1-07 (OP-10, FE-23) and T1-08 (IF-03, IF-05). Sequence diagram: `T1-06 → T1-07 → T1-08`. T4-03 (Pydantic / OpenAPI) **needs T1-08 first**.

---

## 1. Findings

### 1.1 Current frontend CI (`ci-frontend.yml`)

On `ubuntu-24.04`, Node 24, `npm ci`, then:

| Step | Present? |
|---|---|
| `npm run lint --workspace=@aidjobs/frontend -- --max-warnings 37` | Yes |
| `npm run test --workspace=@aidjobs/frontend` | Yes |
| Secret-guard + env_check tests | Yes |
| npm audit gate | Yes |
| `tsc --noEmit` | **No** |
| `next build` | **No** |
| Path filter | Yes (frontend / packages / lockfile / scripts / this workflow) |

`apps/frontend/package.json` scripts today: `dev`, `build`, `start`, `lint`, `test` — **no `typecheck` script**.

Debt-plan file-area note (Part 4.2): historically “CI configuration in chat 1; type and test fixes inside `apps/frontend` in chat 2”. This execution stream was assigned **both** `.github/workflows/ci-frontend.yml` and `apps/frontend` for the plan; build PRs should still avoid colliding with other agents on the same files.

### 1.2 Local `tsc --noEmit` (optional check, 18 Dec 2026)

Ran `npx tsc --noEmit -p apps/frontend` on the main working copy (tip `523bc70f`).

- **~3883** reported diagnostics.
- Dominant codes: **TS7026** (~3611), **TS7016** (~90), **TS7006** (~149) — cascade from **missing `@types/react` / `@types/react-dom` in `node_modules`** (`npm ls @types/react --workspace=@aidjobs/frontend` empty; packages are in `package.json` + lockfile but not installed in this tree).
- Residual codes that may survive a clean `npm ci`: **TS2322** (~13, mostly React `key` on child props), **TS2503** (`React` namespace), **TS18046** (`unknown` in `CrawlReviewModal`, `PublicSite`), **TS7053** (index signatures in `Composer`). Treat as **unproven until CI/`npm ci` workspace**; do not assume the tree is type-clean.

**Recommendation for build:** first action on the build branch is `npm ci` in a clean worktree, then capture the real `tsc` list; fix until green **before** wiring the CI gate (or land CI + fixes in one PR that stays red until green).

`next build` was **not** run here (slow; would pull env / network). Soft-fail paths already exist for build (see §3).

### 1.3 Behaviour-test coverage vs T1-07 action

Debt **action:** behaviour tests for **search, job, landing, 404/error** pages. Debt **what** also lists sitemap, middleware, rate limiter as untested.

| Surface | Today | Gap |
|---|---|---|
| Job page | `app/__tests__/job-page-gone.test.tsx` (gone/missing → 404; error throws); structured-data escape | Happy-path render with mocked public job still thin |
| Landing page | `landing-cache-errors.test.tsx` (throw on backend error; one 200 render) | Narrow; not a full landing behaviour suite |
| Search / home | Many lib tests (`discoverySearch`, `homepageBootContract`, composer…); **no** page-level render of `app/(site)/page.tsx` / `PublicSite` seed path | Page behaviour gap |
| 404 / error UI | **No** `app/**/not-found.tsx` or `error.tsx` in the tree; job/landing use `notFound()` / throw | Add Next default behaviour tests **or** introduce thin `not-found`/`error` only if product wants custom copy — prefer tests of current `notFound()` / throw contracts first |
| Sitemap | `siteSearchFiles.test.ts` (mocked loaders) | Adequate smoke; keep |
| Middleware | `middleware.ts` (indexable host → `X-Robots-Tag`) | **No dedicated test** — add under T1-07 |
| Rate limiter | Backend `app/rate_limit.py` (not frontend) | **Out of `apps/frontend` file area**; do not pull into T1-07 frontend PR (track under T6-04 / backend chat) |

### 1.4 The silent drop bug (T1-08 / IF-03)

In `loadJobs.ts` `ingestItems`:

1. Any item with a string `id` is added to `seen`.
2. `toRawJob` returns `null` when `id` / `title` / `org_name` / `apply_url` missing or blank → job omitted from `byId`.
3. Completeness check is `seen.size < total`, **not** `byId.size === total`.

So a renamed field (e.g. `org_name` → `organization`) still “passes” the count check while **cards vanish**. The same `toRawJob` pattern is duplicated in `discoverySearch.ts`. Landing `mapLandingJob` / `mapCatalogItem` and public `mapJob` also return `null` / incomplete without failing the surrounding list count.

Existing Jest fixtures exercise happy paths and status mapping; they do **not** pin backend-authored golden JSON against mappers with a **fail-on-drop** assertion.

### 1.5 Contract drift already visible (goldens should catch)

| Issue | Evidence |
|---|---|
| Discovery / index card includes `ein_verified`; Meili card key list may not | `public_search_index.project_card` sets `ein_verified`; `search.SEARCH_CARD_VIEW_KEYS` omits it; FE `toRawJob` reads it |
| Two backend card projectors | `project_card` (index) vs `project_search_card_item` (Meili/DB view=card) |
| Landing list fields include `us_state`; FE landing card mapper does not map it | Backend `_LIST_FIELDS`; FE `mapLandingJob` |

Goldens + drop tests document the **intended public contract**; fixing Meili keys / unused fields is a **follow-up** if a golden fails (do not silently widen mappers without product intent).

---

## 2. Recommended approach (combined plan, two build PRs)

**One plan document (this file). Two sequential build PRs.** Do not combine with T4-03.

| Order | PR | Owns | Why |
|---|---|---|---|
| **1** | **T1-07 readiness + T1-08 goldens** | `apps/frontend/**` primarily; may add `scripts/` helper for stub if kept under repo scripts used only by frontend CI | Make `tsc` green; add stub + behaviour tests; add four golden JSON + fail-on-drop Jest tests; add `typecheck` script. Prove locally / on PR with optional workflow edit only if needed for path filter. |
| **2** | **T1-07 CI wire-up** | `.github/workflows/ci-frontend.yml` (+ tiny stub script path if not in PR1) | Add `tsc --noEmit` and `next build` (stub up) **after** PR1 is green on `main`, so main never sits with a permanently red new gate. |

**Alternative (acceptable if one agent owns both paths and wants one merge):** single PR with frontend fixes **and** CI steps, merge only when CI green. Slightly higher review risk; debt plan preferred the CI-vs-frontend split historically.

**Not recommended:** enabling CI gates before typecheck is green (blocks all frontend PRs).

**T1-08 before or with T1-07 tests:** ship goldens in **PR1** (same frontend PR). Sequence `T1-07 → T1-08` in the debt diagram means “CI package then contracts,” but goldens do not need the CI workflow change; putting them in PR1 gives drop protection earlier and feeds T4-03.

---

## 3. Stub-backend strategy for `next build`

### 3.1 What the production build actually fetches

During `NEXT_PHASE=phase-production-build`:

| Route / module | Fetch | If backend down |
|---|---|---|
| `app/(site)/page.tsx` | Discovery search (+ closing-soon) | Soft-fail: warns, ships frame without seed |
| `lib/site/publicStats.ts` | Discovery size=1 + facets | Returns `null` |
| `app/sitemap.ts` | `loadOpenJobs(discovery)` + `loadLandingsCatalog` | Soft-fail: homepage/static entries only |
| Dynamic job / landing pages | `generateStaticParams() → []` | **Not pre-rendered** at build |

So a bare `next build` can succeed with **no** backend today. The debt action still wants a **stub** so CI proves the fetch paths and does not silently depend on soft-fail forever.

### 3.2 Recommended stub (minimal Node HTTP server)

- **Location:** e.g. `apps/frontend/scripts/ci-stub-backend.mjs` (or `scripts/frontend-ci-stub-backend.mjs`). Zero new runtime deps: Node `http` only.
- **Bind:** `127.0.0.1` ephemeral or fixed high port (e.g. `18080`).
- **Env for build:** `NEXT_PUBLIC_API_URL=http://127.0.0.1:18080` (no trailing `/api`).
- **Handlers (JSON envelopes matching live shapes):**
  1. `GET /api/search/query` — `status: ok`, `data: { items: [<one search card>], total: 1, page, size, source: 'index', facets?: {}, open_count?: 1 }`. Honour `discovery=true` the same way.
  2. `GET /api/public/landings` — `status: ok`, `data: { items: [<one catalog item>], index_on: 3 }`.
  3. `GET /api/public/landings/:kind/:slug` — optional for build; include for stub completeness / behaviour tests.
  4. `GET /api/jobs/:id/public` — optional for build; include for behaviour tests against stub.
  5. `GET /api/healthz` — `{ status: 'ok' }` optional.
- **CI step sketch:** start stub in background → `npm run build --workspace=@aidjobs/frontend` → always stop stub (`trap` / PowerShell `finally` equivalent in bash `trap`).
- **Do not** point CI at production Lightsail / Vercel backend. **Do not** require database or Meilisearch.

### 3.3 Soft-fail policy

Keep soft-fail for real Vercel builds if the stub is CI-only. Optionally add a CI-only env `AIDJOBS_FRONTEND_BUILD_REQUIRE_API=1` later so soft-fail becomes hard-fail in CI only — **not required for v1** if the stub is always up during the CI build step.

---

## 4. Golden fixture list (the 4 public shapes)

Aligned with T4-03 “4 backend projections vs 4 frontend mappers”:

| # | Shape | Backend writer | HTTP surface | Frontend reader / mapper | Proposed fixture path |
|---|---|---|---|---|---|
| 1 | **Search / discovery card** | `project_card` (`public_search_index.py`); Meili path `project_search_card_item` + `SEARCH_CARD_VIEW_KEYS` (`search.py`) | `GET /api/search/query?…&view=card` (and discovery) | `toRawJob` in `loadJobs.ts` **and** `discoverySearch.ts` (keep in sync or extract shared mapper in the same PR) | `apps/frontend/lib/__tests__/fixtures/public/search-card.json` |
| 2 | **Public job detail** | `public_job_payload` + `_PUBLIC_FIELDS` (`public_job.py`) | `GET /api/jobs/{id}/public` | `mapJob` in `loadPublicJob.ts` | `…/fixtures/public/public-job.json` |
| 3 | **Landings catalog item** | `catalog_public_view` (`landings.py`) | `GET /api/public/landings` | `mapCatalogItem` in `landings.ts` | `…/fixtures/public/landing-catalog-item.json` |
| 4 | **Landing job card** | Jobs capped on landing (`_LIST_FIELDS` / `_jobs` → `jobs` in `find_landing`) | `GET /api/public/landings/{kind}/{slug}` → `data.jobs[]` | `mapLandingJob` in `landings.ts` | `…/fixtures/public/landing-job-card.json` |

**Envelope vs item:** fixtures store the **item object** the mapper consumes (plus a short comment file or `_meta` only if needed). Jest wraps envelopes when calling loaders.

**Authoring rule:** each golden is copied from a **backend unit projection** (or a frozen response recorded from backend tests), not hand-invented FE-only shapes. Prefer generating once from `project_card` / `public_job_payload` / `catalog_public_view` / capped landing job in a backend test export, then commit the JSON on the frontend side for Jest. Cross-language generation in CI is **out of scope** for T1-08 (that is closer to T4-03); T1-08 is **committed JSON + FE fail-on-drop**.

**Fail-on-dropped-items (required assertions):**

1. Mapper returns non-null for each golden.
2. Every **required** FE field is present and non-empty after map (`id`, `title`, `org`/`org_name`, `apply_url` as applicable).
3. For list loaders: mapping N golden items yields **exactly N** cards (assert `mapped.length === input.length`); a sabotage test renames `org_name` → `orgName` and expects failure.
4. Optionally assert mapped object keys ⊆ expected whitelist (guards accidental leakage; secondary to drop detection).
5. Fix the `seen` vs `byId` hole in `loadOpenJobs` **in the same PR or immediately after goldens**: e.g. also require `byId.size === seen.size` (or count only successfully mapped jobs). That turns IF-03 into a failing production guard, not only a fixture test.

**Shared mapper:** extract one `toRawJob` used by `loadJobs.ts` and `discoverySearch.ts` so goldens cannot drift between the two copies.

---

## 5. Test plan / risks

### 5.1 T1-07 tests (PR1)

1. **Typecheck:** `npm run typecheck` → `tsc --noEmit -p apps/frontend` (or workspace equivalent). Fix until exit 0 after clean `npm ci`.
2. **Behaviour (Jest, mock fetch / stub):**
   - **Home / search seed:** render or invoke `SitePage` with mocked `searchDiscoveryPage` — seed present; soft-fail path still documented.
   - **Job:** extend existing gone/missing/error tests; add one **ok** render path (mocked `JobPageView` ok).
   - **Landing:** extend `landing-cache-errors` with missing → `notFound` / error throw contracts as implemented.
   - **404:** assert `notFound()` digest / behaviour for missing job (already partly covered).
   - **Middleware:** unit-test `middleware()` sets `X-Robots-Tag` when indexable false or non-canonical host; omits/allows when `NEXT_PUBLIC_SITE_INDEXABLE=true` and host allowed (`mayIndexHost`).
3. **Stub + `next build`:** local script documented; CI runs in PR2.
4. Existing suite must stay green (`npm run test --workspace=@aidjobs/frontend`).

### 5.2 T1-08 tests (PR1)

- New `lib/__tests__/publicContractGoldens.test.ts` (name flexible) loading the four JSON files.
- Sabotage / rename cases for drop detection.
- Optional: assert fixture keys match backend constant tuples via a **comment + manual sync** checklist in the test header (full Python↔TS sync = T4-03).

### 5.3 Risks

| Risk | Mitigation |
|---|---|
| `tsc` reveals many real errors | Budget a dedicated type-fix commit series inside PR1; do not enable CI gate until green |
| Local install missing `@types/*` | Always verify with `npm ci` in clean worktree / CI |
| `next build` flakes on timeout | Stub on localhost; short timeouts; no external network |
| Soft-fail hides stub bugs | Stub must return 200 JSON; optional later hard-fail env |
| Fixing `seen` vs `byId` changes sitemap completeness behaviour | Intended; add regression test; monitor sitemap job count after merge (read-only) |
| File collision with other agents | PR1: `apps/frontend` only if possible; PR2: workflow only; stop if A/B touch same paths |
| Rate limiter left untested | Explicit deferral to backend / T6-04 — not forgotten |

### 5.4 Out of scope

- Production crawl, DB write, reindex, Lightsail, Vercel env changes.
- T4-03 OpenAPI / Pydantic models.
- Custom `not-found.tsx` / `error.tsx` UI unless owner asks.
- Editing `AGENTS.md` / `progress-ledger.md` in the build PR unless control room asks after merge.

---

## 6. Owner approval phrases (paste)

**Investigate + plan (this document):**

> **Approve T1-07 + T1-08 plan** in `docs/architecture/t1-07-t1-08-frontend-ci-contract-plan-2026-12-18.md`: investigate accepted; build as two PRs — (1) frontend typecheck green + stub helper + main-page behaviour tests + four public golden JSON with fail-on-drop (+ shared `toRawJob` / `seen` vs mapped count fix); (2) wire `tsc --noEmit` and stubbed `next build` into `ci-frontend.yml`. No production writes/crawl/reindex. Merge of each PR remains a separate approval naming the head commit.

**If the owner prefers a single build PR instead:**

> **Approve T1-07 + T1-08 plan (single PR variant)** in the same file: one PR that lands frontend fixes, goldens, stub, and CI gates together; merge only when CI is green; no production writes.

---

## 7. Plan file path

- Worktree: `c:\Users\DELL\Documents\AidJobs App\AidJobsGit-t1-07-t1-08-plan` on branch `docs/t1-07-t1-08-plan` @ `523bc70f`
- File: `docs/architecture/t1-07-t1-08-frontend-ci-contract-plan-2026-12-18.md`  
  Absolute: `c:\Users\DELL\Documents\AidJobs App\AidJobsGit-t1-07-t1-08-plan\docs\architecture\t1-07-t1-08-frontend-ci-contract-plan-2026-12-18.md`

Main folder left untouched (`AGENTS.md` / `progress-ledger.md` local edits preserved). This plan file is **not** committed or opened as a PR unless the owner asks.
