# T8-03 — Delete unused public AI routes

**Status:** **Done** (build #595, squash `7fc0ef46`, 19 December 2026).

**Scope:** TD-08 security P1 — `T8-03` from `technical-debt-plan.md` (SEC-05), same substance as `T6-08` (EF-02, FM-11, COST-08). One build PR after approval: delete the two public search routes that can call OpenRouter from the async event loop.

**Evidence date:** 19 December 2026. Live tip when investigated: `2d2271e8` (PR #591 T6-04; confirmed on `main` / this worktree).

**Out of scope (hard):**

- No crawl, reindex, EIN match, host deletes, or throwaway clones.
- No **Caddy** change.
- No **T2-09 Remote UX** / production `work_modality` backfill.
- No **T1-01**.
- No deletion of `app/ai_service.py` as a whole, enrichment modules, crawler AI extractors, or admin setup “ai” boolean (dormant / other debt).
- No deletion of non-AI dead routes (`/api/search/facets`, `/api/capabilities`, `/_internal/*`) — those remain **T3-09** (see §2.4).

**Approve phrase (build):**

**Approve build T8-03 (delete unused public AI routes)**

---

## 1. Why this exists

| ID | Finding | Evidence |
| --- | --- | --- |
| **T8-03 / T6-08** | Two **public** routes call into `ai_service` via **blocking** `httpx.Client` + `time.sleep` inside `async def` handlers, with **no body size cap** on `POST /api/search/parse`, and **no in-product caller** after the PublicSite cutover. If `OPENROUTER_API_KEY` were set, a few requests could freeze the single worker and spend money. | `main.py` ~387–459; `query_parser.py` / `autocomplete.py` → `get_ai_service()`; `ai_service._call_openrouter` uses sync `httpx.Client` + retry sleep |
| **T3-09 note** | Among unused routes, **the two AI ones are T8-03** | `technical-debt-plan.md` T3-09 / T8-03 / T6-08 |

Same risk class as other public-surface deletes: **security boundary** (SEC-05) → build gets an independent review; regression risk **very low**.

---

## 2. Current state (investigate)

### 2.1 The two public AI routes (in scope)

| Method | Path | Handler | Downstream |
| --- | --- | --- | --- |
| `POST` | `/api/search/parse` | `parse_search_query` (`main.py` ~387–429) | `app.query_parser.parse_query` → `AIService.parse_query` (or rule fallback if key unset) |
| `GET` | `/api/search/autocomplete` | `autocomplete_suggestions` (`main.py` ~432–459) | `app.autocomplete.get_suggestions` → `AIService.get_autocomplete_suggestions` (or rule fallback) |

Both carry `@limiter.limit(RATE_LIMIT_SEARCH)` (same visitor bucket as live search — T6-04). Neither caps request body size for parse. Both are listed in `tests/test_public_surface.py` `PUBLIC_ROUTES`.

Supporting modules used **only** by these routes (grep 19 Dec 2026):

| Module | Role |
| --- | --- |
| `apps/backend/app/query_parser.py` | Cache + AI/fallback parse; imported only from `main.py` |
| `apps/backend/app/autocomplete.py` | Cache + AI/fallback suggestions; imported only from `main.py` |
| `AIService.parse_query` / `get_autocomplete_suggestions` | Methods on `app/ai_service.py` (~396+, ~522+) — only called from the two modules above |

### 2.2 Frontend surface (proxy allowlist only)

| Path | Role today |
| --- | --- |
| `apps/frontend/app/api/search/[...path]/route.ts` | T6-04 edge proxy; `ALLOWED = {'query','parse','autocomplete','facets'}` — still **forwards** parse/autocomplete to the backend if something hits the site origin |
| Dedicated `app/api/search/parse` / `autocomplete` route files | **Gone** (removed with Trinity / UX-29; confirmed absent under `apps/frontend`) |
| `TrinitySearchBar` | **Gone** — historical consumer of these APIs (`ux-build-plan.md`) |

Live PublicSite search uses **`GET /api/search/query` only** (`lib/site/discoverySearch.ts`, `loadJobs.ts`, admin `JobInspector`). Composer suggestions are **local** (no OpenRouter / parse / autocomplete fetch — `discoveryComposer` tests assert against those names).

### 2.3 Consumer check (no callers)

| Search | Result |
| --- | --- |
| Frontend `*.{ts,tsx,js,jsx}` for `/api/search/parse`, `/api/search/autocomplete`, `get_suggestions`, OpenRouter client calls to those paths | **No product callers** — only `next.config` capabilities rewrite (unrelated) and the catch-all `ALLOWED` set |
| Backend imports of `query_parser` / `autocomplete` | **Only `main.py`** |
| Admin UI | Setup card reads `ai` boolean from `/api/admin/setup/status` (key presence) — **not** these routes; leave that admin field alone in this PR |
| Scripts | No production script hits parse/autocomplete |

**Conclusion:** safe to delete the two routes and their dedicated modules. External undocumented callers are theoretically possible (T3-09 “check access log”); product and repo consumers are **none**. Optional build step: one read-only host access-log sample for those two paths (no deletes) if the owner wants belt-and-braces before merge — **not** a blocker for approving this design.

### 2.4 Related dead public routes — **not** in this PR

T3-09 lists other unused routes in the same neighbourhood. They are **not** AI routes; keep them out of T8-03 so the security PR stays SEC-05-shaped:

| Route | Why adjacent | Why defer |
| --- | --- | --- |
| `GET /api/search/facets` | No frontend fetch of this path; discovery uses `facets=true` on **`/api/search/query`** | Substantial tests (`test_search.py`, error-leak suites); Meilisearch-shaped payload; **T3-09** |
| `GET /api/capabilities` | Only `next.config.js` rewrite; no UI fetch | Non-AI feature flags; `test_capabilities.py`; **T3-09** |
| `/_internal/*`, unused admin routes | T3-09 | Different auth / surface |

**Recommendation:** do **not** bundle facets/capabilities into the T8-03 build. A later T3-09 plan can delete them once access-log check (if any) is done.

### 2.5 What must stay

| Keep | Why |
| --- | --- |
| `app/ai_service.py` (core + `enrich_job` + `_call_openrouter`) | Still imported by `app/enrichment.py` / scripts; dormant when key unset — separate dead-code debt |
| `tests/test_public_entries_logging.py` AI logging tests | Cover `_call_openrouter` secret hygiene — still valuable while `ai_service` exists |
| `GET /api/search/query`, status, landings, sitemap, jobs | Live public surface |
| Admin setup `ai:` boolean | Reads env only; not a public AI spend path |
| Local / process `OPENROUTER_*` keys | Local `env_check` 19 Dec: **not set**. Production key status remains **U** until a host check; deleting the routes removes the public spend path either way. Cap provider spend before any future key (T6-08) remains a host/ops note, not code in this PR |

---

## 3. Recommended design (one build PR)

**One PR after plan approval.** Title suggestion: `fix(T8-03): delete unused public AI search routes`.

### 3.1 Backend delete

1. Remove `POST /api/search/parse` and `GET /api/search/autocomplete` handlers and their imports from `apps/backend/main.py`.
2. Delete `apps/backend/app/query_parser.py` and `apps/backend/app/autocomplete.py`.
3. Remove `AIService.parse_query` and `AIService.get_autocomplete_suggestions` (and any helpers used only by them) from `ai_service.py`. Leave `_call_openrouter`, circuit breaker, and `enrich_job`.
4. Update `PUBLIC_ROUTES` in `tests/test_public_surface.py` — drop the two tuples so the inventory stays exact.
5. Remove or rewrite `test_search_parse_and_autocomplete_hide_exception_text` in `tests/test_production_mode.py` (routes gone → delete the test).
6. Grep docs/comments that still treat parse/autocomplete as live public helpers (e.g. stale notes in plans are fine; code comments in rate-limit lists if any).

### 3.2 Frontend allowlist trim

1. In `apps/frontend/app/api/search/[...path]/route.ts`, set `ALLOWED` to `{'query', 'facets'}` (or only `'query'` if facets proxy is also dropped — **recommend keep `'facets'`** until T3-09 deletes the backend route, so behaviour for that path stays 502/backend rather than Next 404 mid-flight). Prefer: **`ALLOWED = new Set(['query', 'facets'])`** — remove only `parse` and `autocomplete`.
2. No UI component changes expected.
3. If any frontend test hard-codes the old allowlist members, update it (none found in product tests at tip; re-check at build).

### 3.3 Tests / CI

| Layer | Change |
| --- | --- |
| `test_public_surface.py` | Drop two routes; assert they are **absent** from registered public routes (inventory already fails if a public route appears without listing — after delete, listing must not keep them) |
| `test_production_mode.py` | Delete parse/autocomplete leak test |
| Optional positive | One tiny test that `POST /api/search/parse` and `GET /api/search/autocomplete` return **404** (FastAPI) — nice-to-have, not required |
| Ruff / pytest | Touched files only; CI lists unchanged unless a new test file is added |

Local: from `apps/backend` with `.venv311`, run the exact CI Ruff + pytest subsets that cover the touched modules.

### 3.4 Review and live check

- **Independent review:** yes (public surface / SEC-05). Isolated clone; ~35 minutes; re-run touched tests.
- **Live check after merge:** `GET https://api.aidjobs.co/api/healthz` → `git_sha` matches tip; `POST /api/search/parse` and `GET /api/search/autocomplete` → **404**; home discovery search still works (query only). No crawl; no admin destructive controls; no Caddy change.

### 3.5 Docs after merge (same build PR or tiny docs follow-up)

- Ledger **Done** line for T8-03 / T6-08.
- `technical-debt-plan.md`: mark T8-03 and T6-08 Done (cross-ref); T3-09 text can note the two AI routes removed.
- `debt-register.md` if it gains a T8-03 row later — not present at tip.

---

## 4. Explicit non-goals

- Host access-log archaeology as a plan gate (optional at build).
- Removing `OPENROUTER_API_KEY` from any host `.env` (ops; routes gone first).
- Deleting enrichment / `ai_service` wholesale (T3 / later).
- Meilisearch removal (T3-04).
- Body-cap / async-wrapper “harden in place” — **delete**, do not harden (T6-08 / T8-03 action).

---

## 5. Build PR file budget (expected)

| Area | Files (approx.) |
| --- | --- |
| Routes | `apps/backend/main.py` |
| Delete | `app/query_parser.py`, `app/autocomplete.py` |
| Trim | `app/ai_service.py` (two methods) |
| Frontend | `app/api/search/[...path]/route.ts` |
| Tests | `test_public_surface.py`, `test_production_mode.py` (+ optional 404 assert) |
| Docs after merge | Ledger + TD plan status |

---

## 6. Sequence after this plan PR

1. Owner: **Approve build T8-03 (delete unused public AI routes)**
2. Execution chat: branch from current `origin/main`, implement §3, CI green, independent review, fix findings.
3. Owner: merge approval naming the exact head SHA (backend path change → Lightsail deploy Action).
4. Live check (§3.4); ledger / TD → Done.

---

## 7. Plan PR (this document)

- Docs-only. Worktree `AidJobsGit-t8-03-plan` / branch `docs/t8-03-plan`.
- CI green; **STOP — no merge** of this plan PR until the owner asks.
- No code changes in the plan PR.

---

## 8. Record (after #595)

- **Landed:** PR #595 squash `7fc0ef46` at approved head `52d98e52`. Deleted `POST /api/search/parse` and `GET /api/search/autocomplete`, plus `query_parser` / `autocomplete` and the two `AIService` helpers. Frontend proxy allowlist kept `query` and `facets`.
- **Evidence (live):** healthz `git_sha` matched then-tip `7fc0ef46`. Parse **404**, autocomplete **404**, facets **200**, query **200**. Re-check 20 Dec 2026 ~00:58 IST on tip `2424b7e7`: same status codes.
- **Leftover:** T3-09 still owns `/api/search/facets`, `/api/capabilities`, `/_internal/*`. `ai_service.py` core / enrichment stay. Cap provider spend before any future OpenRouter key (ops note).
