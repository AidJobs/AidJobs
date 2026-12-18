# T2-03 — Daily expiry pass → catalogue rebuild (investigate + plan)

**Date:** 17 December 2026 (written 18 December 2026 IST)  
**Scope:** Investigate + plan only. No build PR in this chat. No production writes / crawl / reindex / Lightsail changes.  
**Live tip at investigate:** `523bc70f` (PR #564 Gate 8 FK).  
**Debt row:** `technical-debt-plan.md` T2-03 — *The daily expiry pass does not tell the search index and landings; they catch up only at the next crawl or hourly pass* (`orchestrator.py` daily-pass path; ARCH-08). Action: *Trigger the same rebuild scheduler after the daily pass*. Regression risk: Low.

---

## 1. Findings (what happens today)

### 1.1 Two paths that close jobs

| Path | When | Catalogue caches after |
|---|---|---|
| Crawl finish (`finish_run`) | After every successful `_finish` commit | **Yes** — `schedule_catalogue_rebuild(True, changed=crawl_changed_catalogue(result))` plus optional `drop_ids_or_schedule_rebuild` for absence-expired ids |
| Daily pass (`daily_pass_once`) | Once per DB calendar day from `scheduler_loop` (retries same day while `left` / `shelf_left`) | **Partial** — search-index drop + Google/IndexNow notify only; **no** `schedule_catalogue_rebuild` |

### 1.2 Crawl finish (working reference)

`finish_run` after a successful commit (`apps/backend/orchestrator.py` ~1101–1137):

1. If `expired_ids`: `drop_ids_or_schedule_rebuild(expired_ids)` (in-memory purge of the public search index; full rebuild only if drop fails).
2. Always: `schedule_catalogue_rebuild(True, changed=crawl_changed_catalogue(result))` — coalesced title-facts → landings → search index (`app/catalogue_rebuild.py`).
3. Search-engine notify via `schedule_notify_after_finish(...)`.

`crawl_changed_catalogue` (`orchestrator.py` ~100–111) treats any non-empty `created_ids` / `updated_ids` / `returned_ids` / `expired_ids` / `unsuppressed_ids` as a catalogue change (`changed=True` → 5-minute gap). Quiet re-observe crawls use `changed=False` → up to 1-hour idle gap.

### 1.3 Daily pass (gap)

Production entry: `async def daily_pass_once` (`orchestrator.py` ~1750–1766), called from `scheduler_loop` (~2050).

1. `_daily_pass_prepare` — `contracts.expiry.daily_pass` (deadline expire + 90-day description drop) + optional D-7 unread suppress. Commits. Builds `immediate_deleted_ids` = deadline expired + unread suppressed.
2. `_notify_daily_deleted(immediate)` — `drop_ids_or_schedule_rebuild` + `schedule_notify_after_finish(deleted_ids=...)`.
3. `_daily_pass_apply_shelf` — outbound shelf probes (may expire more ids).
4. `_daily_pass_combine` — merges ids; stamps `_daily_pass_day` when leftovers clear.
5. `_notify_daily_deleted(shelf_expired_ids)` — same drop + notify for shelf expires.

**Missing:** any call to `schedule_catalogue_rebuild`. Confirmed by searching `orchestrator.py`: the only `schedule_catalogue_rebuild` call site is inside `finish_run` (~1109–1113).

Sync helper `_daily_pass_once` (~1739–1748) is for DB/unit tests; it neither notifies nor schedules a rebuild (production uses the async path).

### 1.4 What stays stale until the next crawl / idle hour / restart

`schedule_catalogue_rebuild` runs one ordered pass (`catalogue_rebuild.py` ~54–116): title-facts → load open jobs once → landings `rebuild_from_jobs` → search index `rebuild_from_jobs`.

After the daily pass alone:

| Cache | Effect of daily pass today |
|---|---|
| **Public search index** | Closed/hidden ids are removed immediately via `drop_ids` (`public_search_index.py` ~997–1031). Facets/open_count that depend on the purged list update for those ids. Full rebuild only if `drop_ids` throws. |
| **Landings catalog** | **Stale.** Landings have no `drop_ids`; only full `rebuild_from_jobs` / `rebuild_sync` (`landings.py` ~611+). Expired / D-7-suppressed / shelf-expired jobs can remain on hub counts and landing cards until the next catalogue pass (crawl finish, idle hourly request from a quiet crawl, or process restart / startup pass). |
| **Title-facts map** | **Stale** for the same reason (only rebuilt inside the catalogue pass). Description drops (90-day retention) also do not refresh facts until a pass runs. |

So the debt-plan wording (“search index and landings”) is slightly broad: search is already patched for deleted ids; **landings (and title-facts) are the clear defect**. A full scheduled rebuild after the daily pass still matches crawl-finish behaviour and heals any drop/rebuild race.

### 1.5 How long “until next crawl or hourly pass” can be

- Scheduler interval is 300 s (`SCHEDULER_INTERVAL_SECONDS`), but catalogue rebuild is **not** on that timer; it is event-driven from crawl finishes (and startup).
- A quiet crawl (`changed=False`) arms at most one pass per `IDLE_GAP_S` (3600 s) — the “hourly pass” the debt row means.
- If no crawl finishes after the daily pass (or only quiet crawls already within the idle window), landings can remain wrong for up to ~1 hour, or longer if the process is idle of finishes.

### 1.6 Related callers (out of scope; do not change)

- `job_management.py` ~783–785 — admin paths already schedule rebuild.
- `public_search_index.drop_ids_or_schedule_rebuild` — rebuild only on drop failure.
- Do **not** revive landings’ older `schedule_rebuild_after_finish` as a second parallel path; crawl finish already moved to the single `catalogue_rebuild` coordinator (`test_catalogue_rebuild.py` asserts finish_run uses `schedule_catalogue_rebuild` only).

---

## 2. Recommended fix (minimal)

**One behaviour change, one call site family:** after a daily pass that actually ran (`outcome is not None`), schedule the same coalesced catalogue rebuild used by crawl finish.

### 2.1 Code change (proposed)

In `apps/backend/orchestrator.py`, inside `daily_pass_once` (and mirror in `_daily_pass_once` only if needed for DB tests that assert rebuild — prefer production async path + unit test with monkeypatch):

After shelf notify (end of `daily_pass_once`), call a small private helper, e.g. `_schedule_catalogue_after_daily_pass(outcome)`:

```text
try:
    from app.catalogue_rebuild import schedule_catalogue_rebuild
    schedule_catalogue_rebuild(True, changed=_daily_pass_changed_catalogue(outcome))
except Exception as exc:
    logger.error("[orchestrator] catalogue rebuild schedule failed after daily pass: %s",
                 redact_exception(exc))
```

**`changed` rule (recommended):**

- `changed=True` when any of: non-empty `expired_ids` (already includes immediate + shelf), or `descriptions_dropped > 0`, or `unread_suppressed > 0` (redundant with ids if ids always populated — use ids + descriptions_dropped as source of truth).
- If the pass ran but changed nothing catalogue-visible (empty ids and zero description drops): **do not schedule** (avoids an extra full DB read on a no-op day). Alternative accepted by debt text: always schedule with `changed=True` whenever `outcome is not None` — simpler, at most one extra pass/day; prefer the conditional form to keep egress low (W-57).

Do **not** change `_notify_daily_deleted`, `drop_ids`, expiry SQL, D-7, shelf probes, crawl `finish_run`, or throttle constants.

### 2.2 Behaviour outside this path

| Path | Change? |
|---|---|
| Crawl finish / absence expiry | No |
| Catalogue debounce / CHANGE_GAP / IDLE_GAP | No (reuse as-is) |
| Search-engine IndexNow/Google notify | No |
| Admin job management rebuild | No |
| Daily pass SQL / once-per-day stamp | No |
| Sync `_daily_pass_once` used by older tests | Optional parity; not required for prod |

### 2.3 Why not landings-only drop?

Landings have no incremental drop API. Adding one would be a larger change than T2-03’s stated action. Reusing `schedule_catalogue_rebuild` matches the debt plan and crawl-finish.

---

## 3. Test plan

### 3.1 Unit (required)

1. **Extend** `tests/test_d7_unit.py::test_daily_pass_notifies_deadline_before_shelf_probes` (or sibling): monkeypatch `schedule_catalogue_rebuild` (or the new helper); assert it is called **once** after both notifies / after combine, with `changed=True` when `expired_ids` / description drops present; assert call order does not move URL_DELETED notify after shelf probes incorrectly (keep existing order asserts).
2. **New unit:** daily pass with empty deleted ids and `descriptions_dropped=0` → `schedule_catalogue_rebuild` **not** called (if conditional scheduling is adopted).
3. **Static pin (optional, cheap):** in `test_catalogue_rebuild.py`, assert `daily_pass_once` source contains `schedule_catalogue_rebuild` (mirror `test_finish_run_schedules_one_catalogue_rebuild`).

### 3.2 Existing suite (required before merge)

- `tests/test_d7_unit.py`
- `tests/test_catalogue_rebuild.py`
- `tests/test_db_egress.py` (throttle semantics unchanged)
- Relevant daily-pass tests in `tests/test_crawl_ownership.py` / `tests/test_expiry.py` if they import orchestrator daily pass (should be unaffected if only async path gains the schedule and exceptions are swallowed like finish_run).

### 3.3 Manual / post-merge (owner-gated; not this PR’s merge gate)

- After deploy: on a day the pass expires ≥1 job, confirm logs show `[catalogue_rebuild] pass armed` after `[orchestrator] Daily pass for …`, then landings open counts no longer include that id (read-only admin/API check). No forced crawl or production reindex script.

---

## 4. Risks / rollback

| Risk | Mitigation |
|---|---|
| Extra full catalogue pass once per day when jobs close | Same coalescing/throttle as crawls; at most one armed pass; W-57 gaps still apply |
| Pass schedules while a crawl-triggered pass is running | Existing `_pending` trailing-edge behaviour; no new concurrency model |
| Double work with `drop_ids` then full rebuild | Same as crawl finish today; acceptable; landings need the full pass |
| Schedule throws | Catch/log like `finish_run`; daily pass and crawls continue |
| Sync test path misses schedule | Document; cover via `daily_pass_once` unit test |

**Rollback:** revert the single orchestrator (+ test) commit / PR. No migration, no env flag required for v1. Optional later: `AIDJOBS_DAILY_PASS_CATALOGUE_REBUILD=0` only if ops want a kill switch — **not** recommended for the minimal PR.

---

## 5. Recommended PR shape (one small PR)

- **Branch:** `fix/t2-03-daily-pass-catalogue-rebuild` (from up-to-date `origin/main`).
- **Files:** `apps/backend/orchestrator.py`; `apps/backend/tests/test_d7_unit.py` and/or `tests/test_catalogue_rebuild.py`; optional one-line debt/ledger note only after merge approval (ledger owned by control room).
- **Not in PR:** production apply, Lightsail restart, crawl, reindex, AGENTS.md / progress-ledger edits unless control room asks.
- **Title sketch:** `fix(T2-03): schedule catalogue rebuild after daily expiry pass`

---

## 6. Owner approval phrase (paste)

> **Approve T2-03 plan** in `docs/architecture/t2-03-daily-expiry-catalogue-plan-2026-12-17.md`: investigate accepted; build the one small PR that calls `schedule_catalogue_rebuild` after a non-empty daily pass (`changed=True` when expired/suppressed/shelf ids or description drops); tests as in §3; no production writes/crawl/reindex in that PR. Merge remains a separate approval naming the head commit.

---

## 7. Plan file path

- Worktree: `c:\Users\DELL\Documents\AidJobs App\AidJobsGit-t2-03-plan` on branch `docs/t2-03-investigate-plan`
- File: `docs/architecture/t2-03-daily-expiry-catalogue-plan-2026-12-17.md`  
  (absolute: `c:\Users\DELL\Documents\AidJobs App\AidJobsGit-t2-03-plan\docs\architecture\t2-03-daily-expiry-catalogue-plan-2026-12-17.md`)

Main folder left untouched (AGENTS.md / progress-ledger.md unstaged edits preserved). This plan file is **not** committed or opened as a PR unless the owner asks.
