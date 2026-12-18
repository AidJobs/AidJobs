# T8-09 + T8-10 — feedparser bytes + apply_url http(s) allowlist

**Status:** Investigate complete; **plan awaiting owner approval**. Plan only. **Do not build** until the approve phrase below is given.

**Scope:** TD-08 security P2 batch — `T8-09` and `T8-10` from `technical-debt-plan.md` (SEC-09, SEC-10). One combined build PR after approval.

**Evidence date:** 19 December 2026. Live tip when investigated: `0b5eba2c` (PR #585 T2-09; confirmed on `main`).

**Out of scope (hard):**

- No crawl, reindex, EIN match, host deletes, or throwaway clones.
- No **T2-09 public Remote UX** (modality field already on tip; this plan does not touch UI copy or filters for Remote).
- No production `work_modality` backfill.
- No production `apply_url` rewrite / mass heal of existing rows (render allowlist covers legacy; admission blocks new ones).
- No feedparser version bump; no outbound-policy rewrite beyond forcing parse-as-bytes.

**Approve phrase (build):**

**Approve build T8-09/T8-10 (feedparser bytes + apply_url http(s) allowlist)**

---

## 1. Why this exists

| ID | Finding | Evidence |
| --- | --- | --- |
| **T8-09** | After the shared outbound fetch returns a **string** body, `feedparser.parse(text)` may treat a URL-shaped string as a remote URL and open its own HTTP(S) request — **bypassing** `contracts/outbound.py` (robots, DNS pin, identity, budget). | Live call sites below; feedparser 6.0.11 docs: *“strings may trigger network I/O… Do not pass untrusted strings”*; verified locally that `.encode("utf-8")` / `BytesIO` yields `status=None` / `href=None` (no fetch) for a URL-shaped body |
| **T8-10** | Admission rejects `mailto:` by prefix only; other schemes (`javascript:`, `data:`, `ftp:`, `file:`, scheme-less `//host/…`) are not blocked. Public and admin UI put `apply_url` straight into `href`. | `contracts/validate.py` `destination_rejection`; render sinks below |

Same risk class (security P2), small diffs, one PR — matches ledger grouping for small same-class work; still a **security-boundary** change so the build gets an independent review.

---

## 2. Current state (investigate)

### 2.1 T8-09 — live `feedparser.parse` call sites

| Site | Path | Body source today |
| --- | --- | --- |
| Shared RSS reader | `apps/backend/crawler_v2/readers.py` `_rss_feed_jobs` ~158–159 | `feedparser.parse(body)` with `body: str` from outbound `Response.body` (`read_listing` ~519: `to_thread(_rss_feed_jobs, first.body, base)`) |
| UN Careers plugin | `apps/backend/crawler/plugins/un_careers_feed.py` `un_feed_jobs` ~92–94 | Same pattern; called from `readers.py` ~1717 |
| Legacy RSS crawler | `apps/backend/crawler_v2/rss_crawler.py` `fetch_feed` ~75–80 | `feedparser.parse(answer.body)` after `fetch_feed_response` (outbound) |

All three paths **already fetch through outbound**. The bug is only the **second** hop feedparser may start when the body looks like a URL.

No other production `feedparser.parse(` call sites under `apps/backend` (grep 19 Dec 2026). Tests stub `feedparser` in `tests/test_outbound_fetch.py` (~682).

**Recommended fix shape:** one tiny helper (e.g. `contracts/feed_parse.py` or a private `_parse_feed_body(body: str | bytes)` next to readers) that always does `feedparser.parse(body if isinstance(body, (bytes, bytearray)) else body.encode("utf-8", errors="replace"))` and is used at all three sites. Prefer **encode to bytes** (TD plan wording) over `BytesIO` — both avoid network; bytes keep call sites one-liners.

**Regression test (required):** pass a body whose **entire text** is a URL that would be fetchable if treated as a URL (e.g. `https://127.0.0.1:9/bypass-outbound`), assert parse completes with **no** `status` / `href` network fields and **without** opening a socket (monkeypatch `feedparser`’s HTTP opener or assert helper never receives a bare `str` that equals that URL). Prefer testing the helper + one reader path (`_rss_feed_jobs` or `un_feed_jobs`) so CI does not hang on a real connect.

### 2.2 T8-10 — admission today

`apps/backend/contracts/validate.py` `destination_rejection` (~53–79):

- Requires non-empty title / `apply_url`.
- Rejects `mailto:` (**prefix** only → reason `"mailto"`).
- Rejects placeholder prefix, search/pagination query shapes, root careers paths, social/vendor destinations.
- Uses `urlparse` for path/query but **never** checks `parsed.scheme ∈ {"http", "https"}` or requires `netloc`.

`DataQualityValidator` / `is_listing_url` in `app/data_quality.py` already require http(s) for **listing classification**, but that is **not** the Gate 3 admission path (`consider` / `rejection_reason`). Persist/upsert go through admission via `contracts/admission` + `validate.consider`.

Existing Gate 3 cases (`tests/test_gate3_contracts.py` ~354+): `mailto` covered; `javascript:` / `ftp:` / `data:` / protocol-relative **not** covered.

### 2.3 T8-10 — render / sink paths (public + admin)

| Surface | File | Behaviour today |
| --- | --- | --- |
| Job Apply CTA | `apps/frontend/components/site/job/JobActions.tsx` ~183–191 | `href={job.apply_url}` |
| Missing-description fallback | `apps/frontend/components/site/job/JobDescription.tsx` ~28–38 | `href={applyUrl}` |
| Structured data / share text | `JobActions` calendar/share strings; `lib/site/jobPostingJsonLd.ts` | Embeds `apply_url` as URL string (JSON-LD already escaped for XSS via T8-01; scheme still trusted) |
| Admin job inspector | `apps/frontend/components/JobInspector.tsx` ~521–551 | `href={displayJob.apply_url}`; `new URL(...)` for open |
| Admin jobs table | `apps/frontend/app/admin/jobs/page.tsx` ~1274–1283 | `href={job.apply_url}` |

Mappers (`toRawJob`, `loadPublicJob`, `landings`) only require non-blank `apply_url` — no scheme filter.

**Recommend:** one shared frontend helper (e.g. `lib/site/safeHttpUrl.ts` → `safeHttpUrl(raw): string | null`) used at every `href={…apply…}` sink above; omit the anchor (or disable Apply) when null. Keep JSON-LD `url` / `sameAs`-style fields on http(s) only (omit or fall back to AidJobs job page URL when unsafe — prefer **omit external apply URL** from JSON-LD rather than inventing mailto). Backend admission is the primary gate; render is defense in depth for legacy rows.

### 2.4 What already helps (do not redo)

- Outbound fetch policy for crawler GETs (`contracts/outbound.py` + `contracts/fetch.py` scheme checks).
- Mailto strip at HTML extract in politeness / link heuristics (rejects mailto links before candidate build in many readers).
- Apply-URL shape / heal (`apply_url_shape.py`, `apply_url_heal.py`) — host/path construction, not scheme allowlist at admission.

---

## 3. Recommended design (one build PR)

**One PR after plan approval.** Title suggestion: `fix(T8-09/T8-10): feedparser bytes + apply_url http(s) allowlist`.

### 3.1 T8-09 — parse as bytes

1. Add a single helper used by all three call sites (§2.1).
2. Encode `str` → `utf-8` (replace errors); pass `bytes` through unchanged.
3. Tests: URL-shaped body does not trigger network; existing RSS/UN feed unit tests still pass (`test_feed_readers.py`, `test_un_careers_feed.py` already on CI list).
4. Optional: assert helper rejects being called in a way that leaves a bare URL `str` to feedparser (unit test on helper only).

### 3.2 T8-10 — admission allowlist

In `destination_rejection`, after non-empty `apply_url` (and preferably **before** path heuristics):

1. `parsed = urlparse(apply_url.strip())`.
2. If `parsed.scheme.lower() == "mailto"` → keep reason `"mailto"` (stable for existing tests / metrics).
3. Else if scheme not in `{"http", "https"}` **or** `netloc` empty → reason `"unsafe_scheme"` (covers `javascript:`, `data:`, `ftp:`, `file:`, `//host/...`, relative paths, bare words).
4. Then continue with placeholder / search / root / social checks as today.

**Do not** change identity / heal / shape modules in this PR.

**Do not** run a production UPDATE to scrub existing `apply_url` values.

### 3.3 T8-10 — render allowlist

1. Add `safeHttpUrl` (or equivalent) on the frontend; unit test with the same bad schemes.
2. Wire JobActions, JobDescription, JobInspector, admin jobs link; JSON-LD omit non-http(s) apply URL.
3. When unsafe: hide Apply CTA (no `href="javascript:..."` fallback).

### 3.4 Tests / CI

| Layer | Add / extend |
| --- | --- |
| Backend | New or extended cases in `test_gate3_contracts.py` for `javascript:`, `data:`, `ftp:`, `file:`, `//evil.example/x`; keep `mailto`. Feedparser bytes test (new small module or `test_feed_readers.py`). |
| Frontend | Helper unit test; optional component assertion that Apply is absent when URL is `javascript:…`. |
| CI lists | Add any **new** test file to `.github/workflows/ci.yml` pytest lists (T1-06 guard). Prefer extending existing listed files when possible. |

Local: Ruff on touched backend files; pytest for the touched modules from `apps/backend` with `.venv311`.

### 3.5 Review and live check

- **Independent review:** yes (security boundary: outbound bypass + public `href` surface). Isolated clone; ~35 minutes; re-run only touched tests.
- **Live check after merge (when build merges later):** public job page Apply still opens an https employer URL; no crawl; no admin destructive controls. Optional: confirm health `git_sha` matches tip. No production DB write.

---

## 4. Explicit non-goals

- Production backfill / delete of non-http `apply_url` rows (render covers; measure later if wanted).
- Changing contract §10 mailto product policy (still rejected; only generalised).
- CSP / headers (T8-02 Done); structured-data XSS escaper (T8-01 Done).
- T2-09 Remote modality public UX.
- feedparser major upgrade or replacing feedparser.

---

## 5. Build PR file budget (expected)

| Area | Files (approx.) |
| --- | --- |
| Helper + 3 call sites | `contracts/feed_parse.py` (new) or private helper; `readers.py`; `un_careers_feed.py`; `rss_crawler.py` |
| Admission | `contracts/validate.py`; `tests/test_gate3_contracts.py` (+ feed test file) |
| Render | `lib/site/safeHttpUrl.ts` (new); `JobActions.tsx`; `JobDescription.tsx`; `JobInspector.tsx`; `admin/jobs/page.tsx`; `jobPostingJsonLd.ts` + tests |
| Docs after merge | Ledger Done line + TD plan / debt-register status for T8-09/T8-10 (same build PR or tiny docs follow-up) |

---

## 6. Sequence after this plan PR

1. Owner: **Approve build T8-09/T8-10 (feedparser bytes + apply_url http(s) allowlist)**
2. Execution chat: branch from current `origin/main`, implement §3, CI green, independent review, fix findings.
3. Owner: merge approval naming the exact head SHA (deploys backend if backend paths change; frontend on Vercel).
4. Live check; ledger / TD row → Done.

---

## 7. Plan PR (this document)

- Docs-only. Worktree e.g. `AidJobsGit-t8-09-10-plan` / branch `docs/t8-09-t8-10-plan`.
- CI green; **STOP — no merge** of this plan PR until the owner asks.
- No code changes in the plan PR.
)
