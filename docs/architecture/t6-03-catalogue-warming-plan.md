# T6-03 — Cold start / catalogue warming (503 + Retry-After; healthz stays responsive)

**Date:** 18 December 2026  
**Scope:** Investigate + plan only. No build in this chat. No production crawl / reindex / EIN / DB writes. No host deletes. No throwaway Lightsail.  
**Live tip at investigate:** `ce8f0019` (origin/main; healthz `git_sha` matched).  
**Debt row:** `technical-debt-plan.md` T6-03 — *A cold landing catalogue is built on the server's main thread, freezing everyone including the health check.* Cited file (stale line range; see §1.1): `landings.py:641-650`; FM-04, EF-03 (A). Action: *"Serve 503 + Retry-After while warming, or build in a background thread with single-flight."* Success criterion (TD § proof table): *cold start answers 503 with Retry-After while the catalogue builds, and `/api/healthz` stays responsive.* Regression risk: Low.  
**Agent:** B (this plan).

---

## 1. Current state (verified at tip `ce8f0019`)

### 1.1 Live paths vs debt-plan cites

| Debt cite | Live at tip | Role |
|---|---|---|
| `landings.py:641-650` | **Stale.** Those lines are `_finish_rebuild_locked_state` (clear `_rebuilding` / `_rebuild_pending`). The freeze path is **`get_live_catalog`** (cold rebuild when `_catalog is None`) plus the two public landing routes that call it **inline** on the async event loop. | Cold landings rebuild |
| FM-04, EF-03 (A) | Audit IDs only in the debt plan (no separate FM/EF essay in-repo). Substance matches: blocking catalogue work on the request / loop path. | Failure / efficiency refs |

Canonical modules for this debt:

- Landing catalog cache + cold path: `apps/backend/app/landings.py` (`get_live_catalog`, `rebuild_sync`, `load_open_landing_jobs`, `schedule_rebuild_after_finish`, unused-in-prod `ensure_startup_rebuild`)
- Coalesced startup / post-crawl pass: `apps/backend/app/catalogue_rebuild.py` (`run_startup_pass`, `ensure_startup_pass`, `schedule_catalogue_rebuild`)
- Public search index (already non-blocking warm): `apps/backend/app/public_search_index.py` (`get_live_index`, `query_discovery`, `index_ready`)
- Lifespan + routes: `apps/backend/main.py` (`lifespan`, `healthz`, `public_landings_catalog`, `public_landing_detail`)
- Frontend (already throws on non-OK; T6-02): `apps/frontend/lib/site/landings.ts`, `apps/frontend/lib/site/landingRoute.tsx`

### 1.2 Startup warming today (background thread, bounded wait)

1. `main.lifespan` awaits **`catalogue_rebuild.ensure_startup_pass()`** once (W-57). Separate per-cache `ensure_startup_rebuild` calls are gone from lifespan (asserted in `tests/test_catalogue_rebuild.py`).
2. `ensure_startup_pass` runs `run_startup_pass` via **`asyncio.to_thread`**, waits at most **`STARTUP_PASS_TIMEOUT_S = 30`**, then lets lifespan continue. On timeout the pass **keeps running in its worker thread**; logs say cold requests still rebuild on demand.
3. One pass: title-facts → one open-job load → `landings.rebuild_from_jobs` → `public_search_index.rebuild_from_jobs`. Module comment: first full description read is ~**85 s** on Lightsail, so the 30 s wait **always** expires before the pass finishes; the server begins accepting traffic with caches still cold for tens of seconds.
4. Scheduler start waits for `index_ready()` (or 90 s) after the pass timeout — search index readiness only, not landings.

### 1.3 Public search index — already degrades without blocking

`get_live_index` **never** inlines a cold rebuild: if not `_built`, it claims a single-flight rebuild (asyncio task or daemon thread) and returns `None`. Callers return `source=warming` empty pages (`query_discovery`, `query_sitemap_jobs`). Healthz reports `search_index: warming|ready` via `index_ready()` only (no DB).

### 1.4 Landing catalogue — still blocks the event loop on cold miss

```text
GET /api/public/landings
GET /api/public/landings/{kind}/{slug}
  → get_live_catalog()          # sync, called directly from async handlers
       → if _catalog is None: rebuild_sync()
            → load_open_landing_jobs()   # psycopg2, statement_timeout 15s, full open set
            → build_catalog_from_jobs(...)
```

Findings:

1. **No `asyncio.to_thread`** on the landing routes — unlike sitemap anomaly / db checks. Sync DB + CPU work runs on the **uvicorn event-loop thread**.
2. **No single-flight on the cold path.** `get_live_catalog` releases `_lock` before `rebuild_sync`. Concurrent cold requests can each start a full load. (`schedule_rebuild_after_finish` has single-flight, but finish_run schedules **`schedule_catalogue_rebuild` only** — landings' own scheduler is unused in production; tests assert `schedule_rebuild_after_finish` is absent from `finish_run`.)
3. While that rebuild runs on the loop thread, **every** async handler stalls — including **`/api/healthz`**, which is otherwise deliberately light (no DB; only `index_ready()` under try/except).
4. Failure today becomes **`InternalError` / 500** (`Landing catalog unavailable` / `Landing unavailable`), not 503 + Retry-After. Empty catalog after a failed rebuild raises `RuntimeError("landings catalog empty after rebuild")`.

Contrast with debt success wording: landings must **answer 503 + Retry-After while building**, and healthz must stay responsive — neither holds for a cold landing hit during / after the startup-pass timeout window.

### 1.5 `/api/healthz` (when the loop is free)

- Methods: GET and HEAD.
- Body: `status`, `message`, `search_index`, optional `git_sha` from `AIDJOBS_GIT_SHA`.
- Does **not** open PostgreSQL (documented in `current-state.md`; matches code).
- Production probe (read-only, 18 Dec 2026): `https://api.aidjobs.co/api/healthz` → **200**, `search_index: ready`, `git_sha: ce8f0019`. No restart / rebuild triggered.

### 1.6 Frontend during a backend outage / 5xx

- `loadLanding`: non-404 failure → `{ kind: 'error', message }`; `landingRoute` **throws** on error (T6-02) so ISR does not cache an unavailable page.
- `loadLandingsCatalog`: `!res.ok` → throw. Sitemap already treats landings failure as soft (keeps going with a log).
- Discovery / sitemap job loaders already retry **503** and honour **Retry-After** (`loadJobs.ts`, `loadSitemapJobs.ts`). Landing loaders do **not** yet retry 503 with Retry-After; throw is enough for T6-02 correctness. Optional later: short retry on SSR if product wants fewer first-paint failures during the ~minute warm window (not required for debt success).

### 1.7 What public routes do during cold start today

| Surface | Cold behaviour |
|---|---|
| `/api/healthz` | Fast **if** loop free; frozen if a landing cold rebuild holds the loop |
| Discovery / sitemap feed | Immediate `source=warming` (HTTP 200, empty) |
| `/api/public/landings*` | Inline `rebuild_sync` → multi-second stall of **all** routes; then 200 or 500 |
| Job-by-id | Separate DB path (T6-01 503 on lookup failure); not the landings catalog |

---

## 2. Recommended design

Meet the debt success criterion explicitly: **503 + Retry-After on cold landings**, **never rebuild on the event-loop thread**, **single-flight warm**, **healthz stays answering**.

Prefer aligning landings with the search-index *control plane* (claim + background work + fast degrade), but use **HTTP 503** (not a 200 empty catalog). An empty landings list would look like “no organisations / countries exist,” which is worse than discovery’s empty warming page.

### 2.1 Non-blocking catalog read API

In `landings.py`:

1. Keep `get_cached_catalog()` as the fast path (return `_catalog` under lock).
2. Change cold behaviour of `get_live_catalog` (or replace call sites with a clearer name, e.g. `get_live_catalog_or_none`):
   - If `_catalog is not None` → return it.
   - Else → **ensure** a single-flight rebuild is running (reuse `_rebuilding` / `_rebuild_pending`, or a small claim helper mirroring `public_search_index._claim_rebuild_locked` + `_spawn_rebuild_task`), then return `None` (or raise a dedicated `CatalogWarming` exception). **Do not** call `rebuild_sync` on the caller’s thread.
3. Spawn work via **daemon thread** or `asyncio.to_thread` from a claimed task — same pattern as `public_search_index._spawn_rebuild_task` — so request handlers and healthz never wait on the SELECT.
4. If `catalogue_rebuild` already has `_pass_running` / holds the index rebuild slot, **do not** start a second open-job load; only wait for that pass to fill `_catalog`. Kick a landings-only rebuild only when no coalesced pass is in flight and the catalog is still empty (startup timeout + pass died, or tests).

### 2.2 Public routes → 503 + Retry-After

In `main.py` `public_landings_catalog` and `public_landing_detail`:

- If catalog unavailable (warming): respond **503** with header **`Retry-After: <seconds>`** (recommend **5** as a default; optionally 10–30 while `_pass_running`). Body: stable JSON detail such as `"Landing catalog warming"` (no secrets, no counts that imply “ready empty”).
- Prefer `Response` / `JSONResponse` with explicit headers over a bare `HTTPException` if FastAPI’s default omits Retry-After consistently — match whatever pattern the codebase already uses for typed 503s; add a tiny helper if needed.
- Detail 404 (unknown kind/slug when catalog **is** ready) stays **404**. Warming must not become a false 404 (T6-01 / T6-02 lesson).
- Keep rate limits on these routes.

### 2.3 Healthz

No change required to healthz logic if landings stop blocking the loop. Optional (out of scope unless cheap): expose `landings_catalog: warming|ready` beside `search_index` for operators — **not** required by T6-03 success text; skip in v1 to keep deploy checks stable.

Add / extend a test in the spirit of `test_db_status_check.test_healthz_answers_while_a_slow_database_check_runs`: while a fake slow `rebuild_sync` / load is in flight on a worker thread after a cold claim, `/api/healthz` returns 200 in &lt; 1 s **and** a concurrent landings GET returns 503 with Retry-After.

### 2.4 Frontend

- **No required change** for debt success: existing throw-on-error already prevents caching bad landings (T6-02).
- Optional follow-up PR: honour Retry-After with 1–2 retries in `loadLanding` / `loadLandingsCatalog` (mirror `loadJobs`), only if live deploys show noisy first SSR failures. Keep out of the first build PR unless tests are free.

### 2.5 Out of scope

- Changing discovery’s `source=warming` 200 behaviour to 503 (T6-09 / T4-03 territory).
- Persisting title facts / incremental catalogue (T6-12).
- Opening the listen port before warm completes (remainder of T6-11) — related but separate; this plan only stops landings from freezing the loop after accept.
- Debt-register / T7-03 edits; production restart to “prove” cold start (prove with tests + optional post-merge observe of a normal deploy’s healthz latency, without forcing a rebuild).
- Deleting unused `landings.ensure_startup_rebuild` / `schedule_rebuild_after_finish` (dead for production scheduling) — optional tidy in a later PR; do not block T6-03.

---

## 3. Build order / PRs

Work from a new worktree on `origin/main` after approve-build. One merge at a time.

| PR | Contents | Why this order |
|---|---|---|
| **PR 1 — Backend warming gate** | `landings.py`: non-blocking cold path + single-flight spawn; `main.py` landing routes → 503 + Retry-After; unit + async concurrency test (healthz + landings during warm); update `test_landings` cold-cache expectations | Delivers the debt success criterion; no frontend required |
| **PR 2 (optional)** | Frontend Retry-After short retry on landings loaders; tests | Only if PR 1 live-check shows SSR noise; otherwise skip |

Independent review: self-review + CI is enough (Low regression risk; mirrors proven search-index pattern). Merge only with named head approval. No production crawl / reindex / EIN as part of verify. After merge: confirm Deploy Lightsail green and healthz `git_sha`; do **not** deliberately restart solely to stress cold start unless the user asks.

---

## 4. Risks

| Risk | Mitigation |
|---|---|
| Second catalogue load races the startup pass | Prefer “pass already running → do not claim landings-only rebuild”; share generation / slot with `catalogue_rebuild` where practical |
| 503 mistaken for permanent outage by monitors | Retry-After + short window; healthz stays 200; landing routes only |
| False 404 while warming | Routes must branch warming (503) before `find_landing` 404 |
| Concurrent cold stampede | Single-flight claim before spawn (copy search-index pattern) |
| Collision with T6-11 / T6-12 | §5; landings-only files in PR 1 |
| Stale debt line numbers | This plan records live symbols; optional later TD cite fix (not this PR) |

Regression risk remains **Low** as in the debt row.

---

## 5. Collisions

| Item | Note |
|---|---|
| `apps/backend/app/landings.py` / landing routes in `main.py` | **T6-03 owns** for this build |
| `catalogue_rebuild.py` | Touch only if needed to expose “pass running” / avoid double load; keep changes minimal |
| `public_search_index.py` | Reference pattern only; do not change warming 200 behaviour in T6-03 |
| T6-11 (listen before warm) | Complementary; do not expand PR 1 into deploy/Caddy work |
| T6-12 (persist facts / incremental) | Speeds warm later; not required to stop the freeze |
| T4-03 (status-code policy) | T6-03 implements the landings slice of “503 + Retry-After for warming” |
| Frontend landings / T6-02 | Compatible; throw-on-503 already correct |
| Debt-register / T7-03 | Other agents; do not edit in the build PR unless control-room asks |

---

## 6. Owner approval

Exact phrase to approve this plan (investigate + design only; authorises the follow-on build chat to implement **PR 1** as above, then optional PR 2 with its own usual merge approval naming the head):

**Approve build T6-03 (catalogue warming 503 + Retry-After / healthz stays responsive)**

Does **not** approve: merge of a build PR, production crawl/reindex/EIN/DB writes, host deletes, throwaway Lightsail, forced production restart for cold-start stress, T6-11/T6-12 scope, or debt-register / T7-03 edits.

---

## 7. Path of this plan file

`docs/architecture/t6-03-catalogue-warming-plan.md`  
Worktree: `c:\Users\DELL\Documents\AidJobs App\AidJobsGit-t6-03-plan`  
Branch: `docs/t6-03-plan` @ `ce8f0019`
