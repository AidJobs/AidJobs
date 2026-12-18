# T6-04 — Visitor vs edge rate limits (shared Vercel/Caddy bucket; 429 retry; sitemap)

**Date:** 19 December 2026  
**Scope:** Investigate + plan only. No build in this chat. **No Caddyfile change in the build that follows this plan unless a later PR is named and approved.** No production crawl / reindex / EIN / DB writes. No host deletes. No throwaway Lightsail.  
**Live tip at investigate:** `0b5eba2c` (origin/main; healthz `git_sha` matched).  
**Debt row:** `technical-debt-plan.md` T6-04 — *All visitors may share one abuse-limiter bucket (the backend sees Vercel's address); 429 is retried by the website; sitemap competes for the same 120/min.* Cited: `rate_limit.py`, `Caddyfile`; EF-01, SEC-03, FM-14, COST-06 (A; real address **U**). Action: *"Read-only check of the address in the log; trusted client-address header with a shared secret; separate limit for the website's own servers; remove 429 retry without jitter; test."* Success (TD § proof table): *The log shows distinct visitor addresses (or a shared-secret client header), and the website's own server traffic has its own limit.* Regression risk: Low.  
**Agent:** B (this plan).  
**TD split (mandatory):** **App / rate_limit code** (chat 2 / public site) lands first. **Caddy** (chat 1 / infra) is a **named follow-on only** — not part of the first build PR, and not implied by approving this plan.

---

## 1. Current state (verified at tip `0b5eba2c`)

### 1.1 Live paths vs debt-plan cites

| Debt cite | Live at tip | Role |
|---|---|---|
| `rate_limit.py` | `apps/backend/app/rate_limit.py` — `Limiter(key_func=get_remote_address)`; `RATE_LIMIT_SEARCH` default **120/minute** (prod) / 60 (dev); `RATE_LIMIT_LOGIN` 10/min; `RATE_LIMIT_SUBMIT` defined but **unused** | Abuse limiter |
| `Caddyfile` | `infra/lightsail/Caddyfile` — `api.aidjobs.co { encode gzip; reverse_proxy 127.0.0.1:8000 }` only; **no** client-IP header rewrite, strip, or rate limit | TLS + reverse proxy |
| EF-01, SEC-03, FM-14, COST-06 | Audit IDs only in the debt plan. Substance matches: shared edge IP → one bucket; 429 retries amplify; sitemap + search share one limit | Failure / security / cost refs |

Canonical modules:

- Limiter: `apps/backend/app/rate_limit.py`
- Decorated public routes: `apps/backend/main.py` (`/api/search/query`, `/api/search/parse`, `/api/search/autocomplete`, `/api/sitemap/jobs`, `/api/sitemap/anomaly`, `/api/public/landings*`)
- Login limiter: `apps/backend/app/admin_auth_routes.py` (same `get_remote_address` key)
- Frontend 429 retry: `apps/frontend/lib/site/loadJobs.ts`, `discoverySearch.ts`, `loadSitemapJobs.ts`
- Site → API path: Vercel SSR/`backendOrigin()` direct to `NEXT_PUBLIC_API_URL`; browser search via Next **rewrite** (`next.config.js` → backend); admin via `backendProxy`
- Edge: Caddy → uvicorn `127.0.0.1:8000` (`infra/lightsail/aidjobs-backend.service`; **no** extra `--forwarded-allow-ips` flag; uvicorn default trusts `127.0.0.1`)

### 1.2 How the limiter keys a request today

```text
slowapi Limiter(key_func=get_remote_address)
  → request.client.host   # NOT X-Forwarded-For (that is get_ipaddr, unused)
```

`get_remote_address` (slowapi) returns only `request.client.host`. Uvicorn's **ProxyHeadersMiddleware** is on by default and, with `FORWARDED_ALLOW_IPS` defaulting to `127.0.0.1`, rewrites `request.client` from Caddy's `X-Forwarded-For` when the TCP peer is loopback. So the key is:

1. **Direct browser → `api.aidjobs.co`:** likely the real visitor address (Caddy XFF → uvicorn client).
2. **Anything via Vercel** (SSR `fetch` to API, ISR/sitemap, Next rewrite of `/api/search/*`): Caddy sees **Vercel egress**, so many visitors / builds **share one (or a few) address bucket(s)** under the same 120/min.
3. If proxy headers were ever misconfigured, every request would collapse further to **`127.0.0.1`**.

There is **no** trusted shared-secret client header today. Spoofing `X-Forwarded-For` from the public internet is limited by Caddy overwriting / appending XFF for the immediate peer; there is still no app-level “only trust client IP when secret matches” path for Vercel-originated traffic.

### 1.3 Routes sharing `RATE_LIMIT_SEARCH` (120/min)

| Route | Caller that matters |
|---|---|
| `GET /api/search/query` | Home SSR + browser discovery (rewrite); legacy open-jobs paging |
| `POST /api/search/parse`, `GET /api/search/autocomplete` | PublicSite helpers |
| `GET /api/sitemap/jobs` | Vercel sitemap build (`loadSitemapJobs`) — chunked but still limited |
| `POST /api/sitemap/anomaly` | Sitemap zero alert |
| `GET /api/public/landings*` | Landing SSR / sitemap landings |

Sitemap no longer needs hundreds of card-sized search pages (T6-06 feed), but it **still** uses the same limiter class and key as interactive search. A busy revalidate + visitor burst can still starve each other under one Vercel IP.

`RATE_LIMIT_SUBMIT` is imported in `main.py` but never applied — ignore in build unless cleaning is free.

### 1.4 Frontend 429 behaviour (amplification)

| Module | Retries 429? | Backoff |
|---|---|---|
| `loadJobs.ts` (`fetchSearchPage`) | **Yes** — `RETRYABLE_STATUSES = {429, 503}`; up to `OPEN_JOBS_MAX_RETRIES` (3) | Exponential 250×2^n capped 4s; honours Retry-After seconds; **no jitter** |
| `discoverySearch.ts` | **Yes** — same set + `retryDelayMs` | Same |
| `loadSitemapJobs.ts` | **Yes** — 429 and 503 | Exponential only (no Retry-After parse); **no jitter** |
| Admin `backendProxy` | No retry loop for 429 | Maps 429 → user message |

Debt wording: *remove 429 retry without jitter*. Retrying 429 against a **shared edge bucket** makes the outage worse (COST-06 / FM-14). Recommendation below: **stop retrying 429** on website→API loaders; keep short 503 retries (warming).

### 1.5 Production evidence (read-only, 19 Dec 2026)

- `GET https://api.aidjobs.co/api/healthz` → **200**, `search_index: ready`, **`git_sha: 0b5eba2c`**, `Via: 1.1 Caddy`, `Server: uvicorn`, `X-Request-Id` present. No secrets printed.
- **Address-in-log sample:** not taken in this chat (needs host journal / temporary key log via SSH). Debt marks real address **U**. Treat **verify-first** as **step 0 of the build** (read-only `journalctl` / one-line rate-limit key log on a canary request), not a blocker for approving the design. Success still allows *“or a shared-secret client header”* if logs stay hard to sample.

### 1.6 Ownership split (already in technical-debt-plan §4.2)

| Part | Owner chat | Files |
|---|---|---|
| **T6-04 code** | Chat 2 (public site) | `apps/backend/app/rate_limit.py`, `main.py` (decorators / helpers), `apps/frontend/**` loaders / optional thin proxy, tests |
| **T6-04 Caddy** | Chat 1 (infra) | `infra/lightsail/Caddyfile` (+ host install) — **only after** code merges and a **named** Caddy PR is approved |

This plan’s approve phrase authorises the **app-first** build only.

---

## 2. Recommended design

Meet the debt success criterion: **distinct visitor keys *or* a shared-secret client header**, and **website server traffic on its own limit**. Prefer app-enforced trust (secret required before any client-IP header is believed) so Caddy is optional defense-in-depth.

### 2.1 App: trusted edge identity + dual buckets

In `rate_limit.py` (and thin helpers as needed):

1. **New env (placeholder in docs only):** e.g. `AIDJOBS_EDGE_RATE_SECRET` — random high-entropy value on Lightsail **and** Vercel (server-only; never `NEXT_PUBLIC_*`). Check presence with `node scripts/env_check.mjs`; never print the value.
2. **Headers (names can be bikeshed in build; recommend):**
   - `X-AidJobs-Edge-Key: <secret>` — proves the caller is the website (or another trusted edge). Compare with `hmac.compare_digest` (same pattern as `INTERNAL_API_KEY` in `pipeline_api.py`). **Do not reuse `INTERNAL_API_KEY`** (different blast radius; `_internal` routes).
   - `X-AidJobs-Client-Ip: <visitor>` — optional; **ignored unless** the edge key is valid. Single IP / first hop only; reject empty, spoofed lists, and non-IP shapes.
3. **`key_func` behaviour:**
   - Valid secret + valid client IP → key `visitor:<ip>` (per-visitor abuse limit; use existing `RATE_LIMIT_SEARCH` or keep 120/min).
   - Valid secret, **no** usable client IP (pure SSR/sitemap without a browser hop) → key `website:<stable>` under a **new** `RATE_LIMIT_WEBSITE` (recommend **600/minute** default, env-overridable) so sitemap + ISR do not share visitor buckets and do not starve on 120.
   - No / invalid secret → today’s `request.client.host` (direct API clients, bots hitting `api.aidjobs.co`).
4. **Never** trust `X-Forwarded-For` / `X-Real-IP` / `X-AidJobs-Client-Ip` from unauthenticated callers for limiting. Optional debug log: rate-limit **key class** (`visitor` / `website` / `direct`) + redacted / hashed suffix — not the secret, not full IP in INFO if privacy (T8-06) prefers hash; build may log IP at DEBUG only for the verify step.
5. Apply the same `key_func` to login limits (admin still keyed by real/direct IP when not using the edge secret).

### 2.2 Frontend: send the secret on server fetches; stop 429 amplification

1. **Server-only fetches** (`backendOrigin()` paths: homepage SSR discovery, job/landing loaders, `loadSitemapJobs`, any other Node `fetch` to the API): attach `X-AidJobs-Edge-Key` from env; when a visitor request context exists, forward `X-AidJobs-Client-Ip` from the incoming `x-forwarded-for` / `x-real-ip` **first** address.
2. **Browser path via Next rewrite:** rewrites **cannot** inject secrets. **Recommend** (same build PR if small): replace `/api/search/:path*` rewrite with a thin **Route Handler** (or extend an existing public proxy pattern) that adds the edge key + client IP, then forwards. Keep admin on `backendProxy`. If that is too large for one PR, **PR 1** still ships website-bucket + SSR headers + 429 fix; **PR 1b** converts the search rewrite — say so in the build PR description. Direct `api.aidjobs.co` CORS browser calls (if any) stay on `direct` keys.
3. **429 retries:** remove **429** from retryable sets in `loadJobs.ts`, `discoverySearch.ts`, and `loadSitemapJobs.ts`. Keep **503** retries (warming / T6-03). Do **not** add jittered 429 retries — debt’s safer reading is stop the stampede. Update unit tests (`siteLoadJobs.test.ts`, discovery tests) accordingly.
4. Surface a clean error on persistent 429 (existing proxy message is fine for admin; public loaders already throw).

### 2.3 Sitemap vs interactive limits

- With a website bucket (§2.1), sitemap feed traffic authenticated as edge no longer burns visitor 120/min.
- Optional tightening in the same PR: `@limiter.limit(RATE_LIMIT_WEBSITE)` (or a dedicated `RATE_LIMIT_SITEMAP`) on `/api/sitemap/*` only — still behind the same key_func so unauthenticated scrapers stay on the stricter search/direct limit. **Recommend** website limit on sitemap routes + search routes when edge-authenticated; keep 120 for `visitor:` and `direct:`.

### 2.4 Tests (required for debt “test”)

- Unit: key_func — invalid secret ignores client-IP header; valid secret + IP → visitor key; valid secret without IP → website key; missing secret → remote address.
- HTTP: under TestClient, burst past limit returns 429 for one key while another key still 200 (website vs visitor).
- Frontend: 429 is **not** retried; 503 still is (existing warming tests adjusted).
- No secret values in assertions or logs.

### 2.5 Future Caddy change (named; **not** in app PR)

**Out of this approve.** When chat 1 picks it up, a **separate** approved PR should say e.g. **“T6-04 Caddy: strip inbound edge client headers”**:

- In `infra/lightsail/Caddyfile`, strip / overwrite `X-AidJobs-Edge-Key` and `X-AidJobs-Client-Ip` on requests that did not come from the app’s own trust path is **not** quite right for public API — better: **delete those headers from all client requests** at Caddy so only the Next server (which speaks to uvicorn via the public hostname)… wait: Next also hits through Caddy. So Caddy cannot strip the headers globally without breaking the website.

Safer Caddy follow-ons (pick one later, name in that PR):

| Option | Idea | When |
|---|---|---|
| **A (recommend if needed)** | Document that **app auth is sufficient**; Caddy unchanged forever for T6-04 | Default if spoof tests pass |
| **B** | Caddy `request_header` delete of `X-AidJobs-*` **only** if we move website→API to a **private** loopback/VPN path (out of scope) | Large infra |
| **C** | Caddy rate limit / connection limits as a coarse shield (T8-08 adjacent) — **not** visitor identity | Separate debt |

**Plan stance:** first build proves success via **shared-secret client header + website bucket** without editing `Caddyfile`. Any Caddy edit requires its **own** approve phrase and chat-1 ownership.

### 2.6 Out of scope

- Changing login UX / MFA (T8-05).
- Process split / second uvicorn (debt table “one crawl orchestrator” note under another T6 row).
- Meilisearch / OpenRouter limits.
- Debt-register / T7-03 edits unless control-room asks.
- Production crawl, reindex, EIN, host deletes, throwaway Lightsail.

---

## 3. Build order / PRs

Work from a new worktree on `origin/main` after approve-build. One merge at a time.

| PR | Contents | Why this order |
|---|---|---|
| **PR 1 — App rate limits (this approve)** | `rate_limit.py` key_func + env; wire headers from server loaders; optional search Route Handler if fits; remove 429 retries; sitemap/website limit split; backend + frontend tests; short plan record / ledger Done line | Delivers debt success without Caddy |
| **PR 1b (only if deferred)** | Convert `/api/search` rewrite → authenticated proxy | Browser interactive traffic gets visitor keys |
| **PR 2 — Caddy (separate approve; chat 1)** | Only if named (e.g. strip/defense or unrelated T8-08 limits). **Not** authorised by this plan’s phrase | Owns `infra/lightsail/Caddyfile` |

**Independent review:** **Always** — security boundary (shared secret, public surface, spoofed client IP). Isolated clone; ~35 minutes. Self-review alone is not enough.

**Env before/after merge:** set `AIDJOBS_EDGE_RATE_SECRET` on Lightsail and Vercel (same value); confirm with `env_check` lengths only. Merge only with named-head approval. After merge: Deploy Lightsail + Vercel; healthz `git_sha`; optional read-only log sample of key class; **no** crawl/reindex.

---

## 4. Risks

| Risk | Mitigation |
|---|---|
| Secret missing on one side → all website traffic falls into `direct`/Vercel IP bucket again | Fail-soft to current behaviour; alert via existing ops if 429s spike; env_check in deploy notes |
| Client-IP spoofing with stolen secret | Rotate secret; secret only on server envs; independent review; optional later Caddy/private path |
| Website bucket too high → scraper abuse if secret leaks | Rotate; keep visitor limit strict; anomaly mail already exists for sitemap zero |
| Browser rewrite still shared until 1b | Document; prioritise 1b if live 429s on interactive search |
| Privacy (logging IPs) | Prefer key-class + hash in INFO; temporary DEBUG for verify step only |
| Collision with T6-03 landings 503 retries | Keep 503 retry; drop 429 only |
| Caddy accidentally edited in app PR | PR checklist: **no** `infra/lightsail/Caddyfile` in PR 1 |

Regression risk remains **Low** as in the debt row.

---

## 5. Collisions

| Item | Note |
|---|---|
| `app/rate_limit.py`, public routes in `main.py`, frontend loaders | **T6-04 PR 1 owns** |
| `infra/lightsail/Caddyfile` | **Chat 1 only**; not in PR 1 |
| T6-06 sitemap feed | Compatible; may attach website limit — do not rework feed shape |
| T6-03 landings warming | Keep 503 + Retry-After client behaviour |
| T8-05 / T8-06 / T8-08 | Adjacent; do not expand |
| `INTERNAL_API_KEY` / `_internal` | Do not reuse; separate secret |
| Debt-register / T7-03 | Other agents |

---

## 6. Owner approval

Exact phrase to approve this plan (investigate + design only; authorises the follow-on build chat to implement **PR 1** as above, and **PR 1b** if deferred in PR 1; does **not** authorise any Caddy change until a later named approve):

**Approve build T6-04 (visitor vs edge rate limits; app first; Caddy only if named)**

Does **not** approve: merge of a build PR, any edit to `infra/lightsail/Caddyfile`, production crawl/reindex/EIN/DB writes, host deletes, throwaway Lightsail, or debt-register / T7-03 edits.

---

## 7. Path of this plan file

`docs/architecture/t6-04-rate-limiter-plan.md`  
Worktree: `c:\Users\DELL\Documents\AidJobs App\AidJobsGit-t6-04-plan`  
Branch: `docs/t6-04-plan` @ `0b5eba2c`
