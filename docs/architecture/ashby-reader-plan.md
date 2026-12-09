# Ashby listing reader plan (W-38 remainder)

**Status:** P1 cool-down capture **Done** 9 December 2026; **Building** reader (P2) on `feat/ashby-feed-reader`. Plan approved; docs PR #443 merged as `a543a964`.  
**Capture (P1, Verified):** AidJobsBot via shared `fetch_url`. `jobs.ashbyhq.com/robots.txt` **200** allows board paths (`Disallow: /meeting/`, `/b/`, `/api/`); Agency Fund board **200**, title “The Agency Fund Jobs”, `window.__appData.jobBoard.jobPostings` **6**; no challenge. `api.ashbyhq.com/robots.txt` **401** → optional API board GET refused under shared policy (Live stays on board host; field notes from investigate). Raw under gitignored `raw-html/ashby-cooldown-2026-12-09/`; redacted fixture in this PR.  
**Growth §7:** W-38 public feeds — Ashby was deferred until a confirmed employer; Agency Fund now confirms one.  
**Base tip when written:** `origin/main` = `fadee59d` (PR #441). Plan PR rebased onto `1f1e3a31` (#444); reader branch from later `main` including #443.  
**Hard rules:** honest crawler identity only (`AidJobsBot` + `care@aidjobs.co`); robots and refusals fail closed; no UA spoof, challenge solve, or IP rotate; GET-only; no production probe / Activate / crawl / jobs DB write without a separate named approval.

**User decisions remaining:**
1. **Merge approval naming the head** of this reader code PR.
2. **Separate approvals later:** Render Live on the reader tip; W-40 Agency Fund onboard; any Wave B allowlist expand / onboard.

---

## 0. Investigation notes (9 December 2026)

### Starting state (Verified)

| Claim | Evidence |
| --- | --- |
| `origin/main` tip `fadee59d` after `git fetch origin main` | git |
| No Ashby reader / fixtures / `HOST_GROUP_LIMITS["ashby"]` in backend | repository grep |
| W-38 PR #181 shipped Teamtailor / Lever / Personio; Ashby deferred (no step F employer) | ledger W-38 |
| Batch 2 hold: Agency Fund careers 0-admit pending Ashby reader | ledger Batch 2; strategy §13 |
| `confirm.feed_for` already maps `jobs.ashbyhq.com/{board}` → `https://api.ashbyhq.com/posting-api/job-board/{board}` | `tools/survey/confirm.py` |
| CA P0b Ashby rows skipped `robots_refused` | `us-state-ca100-skips.csv` — explained below |

### Confirmed employer (Wave A canary)

| Organisation | Board | Jobs (cool-down) | Notes |
| --- | --- | --- | --- |
| **The Agency Fund** (IRS EIN `932219314`) | `https://jobs.ashbyhq.com/The%20Agency%20Fund` | **6** listed | Careers hub `https://www.agency.fund/careers` links to this board and the public posting API. Own-site HTML alone does not admit. |

InterAction step-E guess `jobs.ashbyhq.com/interaction` → **404** (dead). Do not use as canary.

### Robots posture (AidJobsBot cool-down, 9 December 2026)

| URL | Result | Consequence |
| --- | --- | --- |
| `https://jobs.ashbyhq.com/robots.txt` | **200**; `Disallow: /meeting/`, `/b/`, `/api/` | Board paths `/{board}` and `/{board}/{uuid}` are **allowed** |
| `https://api.ashbyhq.com/robots.txt` | **401 Unauthorized** | AidJobs `robots_verdict` → **`refused`** (user decision 7 November 2026: robots 401/403/429 = refuse). **Live crawl of the public posting API host is blocked** until Ashby serves a normal robots document or a separate contract decision is approved |
| Agency Fund board HTML | **200** | Allowed |
| Agency Fund posting API (manual cool-down GET) | **200**, 6 jobs | Endpoint works; crawler policy still refuses the origin because robots.txt is 401 |

This is why P0b verify marked Ashby boards `robots_refused`: `request_plan` rewrites to `api.ashbyhq.com`, then robots on that host refuse.

### Two data shapes (same board)

| Path | Robots for Live | Payload |
| --- | --- | --- |
| **A — HTML board** `GET jobs.ashbyhq.com/{board}` | Allowed | SPA shell embeds `window.__appData`; `jobBoard.jobPostings[]` has `id`, `title`, `locationName`, `workplaceType`, `employmentType`, `secondaryLocations` (Agency Fund **6**; forus sample **54**). No `publishedAt`, no description, no `jobUrl` in the embed |
| **B — Public posting API** `GET api.ashbyhq.com/posting-api/job-board/{board}` | **Refused** today | Documented JSON (`apiVersion`, `jobs[]` with `jobUrl`, `applyUrl`, `descriptionHtml`/`Plain`, `publishedAt`, `isListed`, …). No key. No pagination |

### Path choice (recommendation)

**Build an HTML `__appData` listing reader** recognised from `jobs.ashbyhq.com/{board}`, GET the board page, parse `jobPostings`, construct apply URLs. Same robots host the browser uses for the public board.

**Do not** register Live fetches to `api.ashbyhq.com` in this reader PR. Keep the documented API as a **future unlock** (small follow-on) if Ashby starts serving a non-401 robots.txt — parser fixtures can still be captured from a cool-down API GET for field reference, but the Live `first_request` stays on the board host.

Rejected: treating 401 robots as allowed for this host (overrides the 7 November decision without a named exception). Rejected: JS/browser crawl of the SPA. Rejected: hitting `jobs.ashbyhq.com/.../api/` (explicitly Disallow `/api/`).

### Repository pattern to mirror

| Piece | Pattern |
| --- | --- |
| Closest sibling | **Lever** recognition + closed catalogue completeness; parse is JSON (from HTML embed) not a separate API host |
| Registration | New `AshbyFeedReader` (or `AshbyBoardReader`) in `api_readers()` **before** `JsonApiReader`, after Personio (W-38 order). If the crawl path classifies the source as `html` because the careers URL is the board page, also ensure probe/`resolve_feed_request` still picks Ashby from address — store Wave A as `source_type` **`api`** with board URL (same class as Lever: board address → feed rewrite). Prefer **`api` + board URL** so `api_readers` run; `first_request` returns the **board HTML GET** (Accept not required to be JSON) |
| Host budget | `budget_group = "ashby"`; `HOST_GROUP_LIMITS["ashby"] = (12, 60.0)` — shared `jobs.ashbyhq.com` |
| Admission | UUID job URLs form a repeated family when ≥2 on one board (`contracts/admission.py` / growth §); still supply `title` + `location_raw` (or Remote) for honesty and single-job boards |
| Fixtures / tests | Verbatim Agency Fund board HTML under `tests/fixtures/ashby/`; unit tests in `test_ats_feed_readers.py` (no network) |

### Apply URL construction

From API cool-down:  
`https://jobs.ashbyhq.com/The%20Agency%20Fund/{id}` and `.../{id}/application`.  
Listing should store the **job page** URL (no `/application`), with the board segment URL-encoded as Ashby serves it. Skip rows without `id` + `title`. Prefer `isListed`-equivalent: HTML embed has no `isListed`; treat all `jobPostings` as listed (API docs say unlisted are direct-link only — they appear absent from the public board embed).

### Field mapping (listing)

| Candidate field | From `__appData` / construction |
| --- | --- |
| `title` | `title` |
| `apply_url` | `https://jobs.ashbyhq.com/{board_seg}/{id}` |
| `reference` | `id` (UUID) |
| `location_raw` / `locations` | `locationName`; if `workplaceType == "Remote"` and empty location → `Remote` + `is_remote` |
| `employment_type` | map `FullTime` / `PartTime` / `Intern` / `Contract` / `Temporary` to existing conventions (mirror Lever/Workable style) |
| `posted_on` | unset on listing (`publishedAt` is API-only and means *last* publish — growth already warns not to treat it as first-seen) |
| `description` | unset on listing; existing job-page enrich within caps may fill later |
| Completeness | One board GET returns the full `jobPostings` array → **closed catalogue complete** when every posting became a candidate (Lever-class `closed_catalogue_report`) |

### Board name recognition

Path first segment after host = board name (may contain spaces / `%20`). Reject empty, `api`, meeting/book paths. No employer allowlist required for recognition (public boards); Wave A onboard list is separate. Name-collision company boards (OpenAI, etc.) stay a **product gate at onboard**, not a reader gate.

### Rejected alternatives

| Alternative | Why rejected |
| --- | --- |
| Live API reader on `api.ashbyhq.com` now | robots.txt 401 → refused under current policy |
| Carve-out: 401 robots = allowed for Ashby API | Needs an explicit new user decision; not this plan |
| Wait for step F InterAction | Board 404 |
| Onboard Agency Fund as general HTML on agency.fund | Already 0-admit; wrong primary |
| Dual-primary Agency Fund own-site + Ashby | One primary: Ashby board |
| Build Taleo / Oracle / Cornerstone / Paycom / Recruitee in this PR | Out of scope; see §8 |

### Out of scope (this plan’s build stream)

JazzHR, Breezy, Taleo, Oracle, Cornerstone, Recruitee, Paycom, SmartRecruiters; Workday description; BambooHR Wave B; CA discovery waves; frontend; production crawl without a later named approval.

---

## 1. Recognition and request shape

1. Host: `(hostname or "").lower() == "jobs.ashbyhq.com"`.
2. Board segment: first path segment, URL-decoded, non-empty; reject reserved prefixes if any appear (`api`, `b`, `meeting` as sole segment).
3. `first_request`: `GET https://jobs.ashbyhq.com/{board_seg}` (preserve encoding Ashby expects; Agency Fund uses `%20`).
4. `marks()`: `__appData` / `jobPostings` / `jobs.ashbyhq.com` board chrome — weaker than a successful parse.
5. Claim: parse yields ≥1 posting with title + id; else empty so other readers may try.

---

## 2. Host-group budget

Add `ashby`: **12 / 60s** in `HOST_GROUP_LIMITS`. Per-host spacing still applies. Tighten later only if Live shows 429 pressure.

---

## 3. Fixtures, tests, canary, probe

1. **Capture (ops, separate approval)** before coding against live HTML:
   - Robots-only GET `jobs.ashbyhq.com/robots.txt` under AidJobsBot (reconfirm).
   - One GET Agency Fund board; save verbatim outside git; commit fixture under `tests/fixtures/ashby/`.
   - Optional: one cool-down API GET for field-reference notes only (not Live path); do not treat API robots 401 as crawlable.
2. **Tests:** board recognition (including spaced names); parse Agency Fund fixture → 6 jobs; sample title/URL/location; completeness; marks; `api_readers` order; host-group constant; **no network**.
3. **Probe:** address recognition via `resolve_feed_request`; Wave A source `source_type=api`, `careers_url` = board URL.

---

## 4. PR split and sequence

| # | Deliverable | Approvals |
| --- | --- | --- |
| **P0** | This plan (docs) | Plan approve + merge naming head. Independent plan review if required by size. |
| **P1** | Cool-down capture (ops; no code) | Explicit capture approval. Fail closed on refuse/challenge. |
| **P2** | Reader code PR (parse + reader + host budget + fixtures + tests + ledger/growth notes) | Covered by plan approve; independent code review; merge naming head; user confirms **Render Live**. **No W-40 in P2.** |
| **P3** | W-40 Wave A onboard Agency Fund only | Separate onboard approval after Render Live; signed-in admin; Package 4 `org_focus`. |
| **P4** (optional) | If `api.ashbyhq.com/robots.txt` becomes 200 allowed: optional API enrich / alternate `first_request` for description + `publishedAt` | Own investigate + plan |

**Recommended Wave A onboard:** **The Agency Fund** only — board URL above, `org_type` `foundation`, `source_type` `api`.

**Default after P0 merges:** build in a **new chat** (handover = ledger + this file), unless the user asks to continue immediately.

---

## 5. Live success criteria (after P3)

| Check | Pass |
| --- | --- |
| Probe | `api` / ashby reader name; admitted > 0 |
| First crawl | `ok` (or designed warn); **0** robots refusals on `jobs.ashbyhq.com` |
| Listing | `listing_complete` true when all `jobPostings` parsed |
| Inserts | Found ≈ 6 (live count may move) |
| Host | No fetches to `api.ashbyhq.com` in crawl logs for this source |

---

## 6. Ledger and growth updates

| When | Update |
| --- | --- |
| This plan PR | Ledger How to resume: Ashby plan drafted, awaiting approve; growth §7 Ashby bullet points here |
| Reader PR merge | W-38 Ashby reader Done; onboard pending |
| After P3 | Production Done line + Package 4 |

---

## 7. Parallel reader build-ahead (recommendation locked in this plan)

**Agree with “build readers ahead so we only run later”** — with a hard scope line:

| Tier | Systems | Action |
| --- | --- | --- |
| **Now (build ahead)** | **Ashby** (this plan) → **JazzHR** (`applytojob.com` XML; step F BURN / Last Mile Health; P0b easy class) → **Breezy** (MAP / IIX confirmed plain pages) | Separate plan per system; ship reader + fixtures **without** requiring a CA scoreboard dependency |
| **Next in growth §7** | Taleo, then Oracle, Cornerstone | Investigate only when a cool-down canary exists; JS-heavy boards stay deferred |
| **Do not front-load** | Paycom, Recruitee, Packard Cornerstone, EDF robots, SmartRecruiters (robots forbid), Dayforce | Held / blocked / low CA ROI — discovery keeps using existing readers |
| **Keep in parallel** | CA discovery waves on **existing** readers | Scoreboard gap (~53) still needs GH/Lever/Workable/HTML finds; do not pause discovery for the whole ATS backlog |

**Multi-agent rules:**

1. **Yes — up to two parallel agents** when scopes do not share hot files: e.g. Agent A builds Ashby (after plan approve) while Agent B **investigates** JazzHR plan only.
2. **One merge at a time** into `main` for anything touching `crawler_v2/readers.py`, `outbound.py` `HOST_GROUP_LIMITS`, or the ledger tip — second PR rebases after the first merges.
3. **Never parallelise W-40 / production crawl** across agents.
4. **Never** open five reader builds at once; approval gates and review quality collapse.

---

## 8. What “done” means for this stream

Reader merged + Render Live + Agency Fund W-40 Done. Further Ashby employers are allowlist-free onboard ops once Live, with the usual company-tenant / entity gates.
