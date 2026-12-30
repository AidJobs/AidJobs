# Apply-link auto-heal plan

**Status:** PR 1 Done, 5 December 2026 (PR #349 `ca182bc`; Render Live confirmed). **PR 2 (stock backfill) skipped**, 5 December 2026 — read-only census: 1,533 open Apply URLs, **0** shape errors / healable **0**. **PR 3a (admin Layer B probe) Done** (health plan PR 2 / PR #354 `237244d`; live-check all inconclusive → stream parked). Optional schedule + §6 expiry remain later, each with its own approve. Both are taken up by the per-job confirmation rule (contract §6 amendment of 31 December 2026) for unconfirmed jobs only (`per-job-check-trial-2026-12-30.md`).  

**Goal:** before a job is stored for the public site, centrally **check** the Apply URL’s construction; when the correct URL is **deterministic**, **rewrite** it (and `canonical_hash`) automatically; when it is wrong and **not** healable, **do not publish** that candidate. Live “page is dead” handling stays a later §6 step (expire, do not invent a link).

## What the user asked for (layman)

| Question | This plan’s answer |
| --- | --- |
| Automatically check Apply links? | **Yes** — shape check on every crawl save (central). Live HTTP check of every job is **not** in this plan’s first PRs (rate-limits / WAF). |
| Automatically correct if wrong? | **Yes when we know the right URL** (e.g. Workday missing board site → insert `/{site}/`). **No rewrite** for closed/404 pages — those need expiry later. |
| Before publish? | **Yes** — heal (or reject) inside `persist_candidate`, the one write path every crawl uses. |
| Centralised? | **Yes** — one heal module + one persist hook. Readers still build links; persist is the safety net. |

## Gap after health PR 1 (honest)

| Piece | Today | Gap |
| --- | --- | --- |
| `contracts/apply_url_shape.py` | Classifies bad shapes; CI + `DataQualityValidator` | **Does not rewrite**; data_quality is **not** on the crawl write path (admin/reports only) |
| Workday reader `_apply_url` | Builds with `/{site}/` | Protects new reads; does not heal if something else writes a bad URL |
| Workday backfill | Fixed 102 live rows | One-shot; not ongoing |
| `check_apply_links.py` | Read-only census / optional probe | Never writes |

So “central check + auto-correct before publish” is **not** finished until heal runs in **persist**.

## Design

### Layer H — heal before identity (every save)

New module `contracts/apply_url_heal.py` (uses `apply_url_shape` + ATS helpers):

1. **Input:** `apply_url`, optional `careers_url`, optional `reference` / title only if a healer needs them.  
2. **Output:** `(url, action)` where `action` is:
   - `ok` — no change  
   - `healed` — URL rewritten to the known-good form  
   - `reject` — definitive bad shape and **no** safe rewrite (do not insert/update as a public job)  
3. **Healers (deterministic only):**
   - **Workday:** if path’s first segment is `job` (or site mismatches board) and `workday_board(careers_url)` yields `(host, tenant, site)`, rebuild with `_apply_url(host, site, path)` (same as backfill). Requires `careers_url` on the persist call.  
   - **Greenhouse** `job-boards.greenhouse.io`: if path is token root or `/jobs` without id — **reject** (cannot invent job id). Absolute `boards.greenhouse.io` / employer domains — leave alone.  
   - **Workable** `apply.workable.com`: missing `/j/` or account root — **reject** unless we can rebuild from `reference` shortcode + account from `careers_url` (when both present → heal).  
   - **BambooHR:** `/careers` or `/careers/list` — **reject** (no job id). `/careers/{id}` ok.  
   - **Personio:** `/xml` or `/job` without id — **reject**; `/job/{id}` ok. Feed absolute links with other paths — leave alone (warning only in shape).  
4. **Unknown hosts / HTML own-site:** never invent a prefix; `ok` unless empty/unparseable → `reject`.

### Persist hook (central)

In `contracts/persist.py` `persist_candidate`, **before** `both_keys` / upsert (same place as `apply_advert_language`):

1. Accept optional `careers_url=` (thread from `SimpleCrawler.save_jobs` / API/RSS save paths that already know the source board).  
2. Run heal on `payload["apply_url"]`.  
3. If `healed`: set `payload["apply_url"]` to the new URL.  
4. If `reject`: return `"rejected"` without writing (caller already counts rejections; log a stable reason `apply_url_unhealable` / shape code — no secret/URL dump beyond existing patterns).  
5. **Identity safety:** when healing changes the URL, look up catalog rows by **union** of `both_keys` for the **original** URL and the **healed** URL (and reference), so an old bad-hash row is updated instead of duplicated. Write `canonical_hash` from the healed URL via existing upsert/`write_key`.  
6. Record a small counter on the run if cheap (optional in PR 1: log only; fill-rate style count later).

### What we explicitly do **not** do here

| Item | Why |
| --- | --- |
| HTTP probe on every job every crawl | Nature/WAF 429; false “fixes” |
| Auto-rewrite from a soft-404 body | No correct Apply URL; needs **expiry (§6)**, separate approve. Expiry: taken up by the per-job confirmation rule (contract §6 amendment of 31 December 2026) for unconfirmed jobs only |
| Merging all reader URL builders into one | Persist heal is the net; readers stay owners of construction |
| Changing `link_validator` production cache semantics | Separate; WAF false positives |

## Scenarios (all covered in this plan’s PRs)

| # | Scenario | Behaviour |
| --- | --- | --- |
| 1 | Workday crawl emits `/job/...` again (reader regression) | Heal with site from `careers_url`; save good URL + hash |
| 2 | Workday crawl emits good `/{site}/job/...` | `ok`; unchanged |
| 3 | Workday site mismatches board (`WrongSite/...`) | Heal to board site when `careers_url` parses |
| 4 | Workday bad shape but **no** `careers_url` passed | `reject` (cannot guess site) — fix caller to pass board URL |
| 5 | DB row still bad-hash; crawl brings same bad path | Heal + match via **original∪healed** keys → update, no duplicate |
| 6 | Greenhouse constructed URL missing job id | `reject` — not published |
| 7 | Workable account root | `reject` unless shortcode+account healable |
| 8 | BambooHR `/careers/list` as apply | `reject` |
| 9 | Personio `/xml` as apply | `reject` |
| 10 | UNICEF / own-site absolute job URL | `ok` (no ATS heal rule) |
| 11 | Soft-404 / closed banner on a good-shaped URL | Unchanged this plan; §6 later. Taken up by the per-job confirmation rule (contract §6 amendment of 31 December 2026) for unconfirmed jobs only |
| 12 | Probe 202/429/WAF | Never heal or expire from that alone |
| 13 | Admin data-quality report | Still flags shape errors; heal reduces live incidence |
| 14 | One-time stock still healable after merge | Dry-run/apply backfill script (Workday-class only), own approve before `--apply` |
| 15 | Render Live after merge | No DB write required for heal code; next crawls heal automatically |

## Pull requests

### Records (with first code PR)

- Mark **Apply-link health PR 1 Done** (merged #347 `daa81b6`; user confirmed Render Live 5 December 2026).  
- This plan **Building**; ledger Next notes auto-heal ahead of UNICEF only for this stream’s close-out (UNICEF remains next crawler description work in a **new chat**).

### PR 1 — heal in persist (this build)

1. `contracts/apply_url_heal.py` + unit tests (heal / reject / ok tables above).  
2. `persist_candidate(..., careers_url=...)` hook + dual-key match when healed.  
3. Thread `careers_url` from HTML/API/RSS save paths into persist.  
4. Extend `check_apply_links.py` output to note “healable” vs “reject-only” for operators (still read-only).  
5. Ledger/plan status; CI lists.  
6. **No** production `--apply` in this PR; **no** §6 expiry; **no** schedule.

### PR 2 — stock backfill — **Skipped**, 5 December 2026

- Census as `aidjobs_readonly` (`check_apply_links.py`, shape only): **1,533** open / **0** shape errors / healable **0**. No dry-run apply script, no `pg_dump`, no `--apply`. New crawls stay covered by persist heal (PR 1).

### PR 3 — Layer B admin / schedule / §6

- **3a Done** (5 December 2026): admin gated Layer B probe on Data Quality (health plan PR 2 / PR #354); live-check Verified (all inconclusive); stream parked.  
- **Later:** optional low-frequency schedule (own approve). Taken up by the per-job confirmation rule (contract §6 amendment of 31 December 2026) for unconfirmed jobs only.  
- Soft-404 / closed-banner → expiry under §6 (contract decision; not while samples stay inconclusive). Taken up by the per-job confirmation rule (contract §6 amendment of 31 December 2026) for unconfirmed jobs only.


## Acceptance (PR 1)

- Unit tests: Workday missing-site heals when `careers_url` set; rejects when unset; Greenhouse missing id rejects; good URLs unchanged.  
- Persist test: healed candidate writes healed `apply_url` / hash; reject does not insert.  
- Dual-key: healed URL updates a row that only matched the pre-heal hash.  
- `careers_url` threaded from save_jobs (test or assertion).  
- No network in heal module.  
- Independent review: **yes** (touches persist / identity / reject path — always-review class).

## Order of work in the build PR

1. Heal module + pure tests.  
2. Persist hook + dual-key + tests.  
3. Thread `careers_url` through crawler save paths.  
4. Check-script healable classification.  
5. Ledger + health plan Done + this plan Building.  
6. Push PR; wait for independent review + CI; merge only with named head approve.
