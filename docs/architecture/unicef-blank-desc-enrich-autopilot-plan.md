# UNICEF blank-desc enrich autopilot

**Status:** Building, 5 December 2026 (plan approved same day). Depends on PR #355 blank-desc enrich path (`run_kind=blank_desc_enrich`, cap 3, ≥1h quiet).

**Goal:** While UNICEF has blank open descriptions, the backend starts enrich by itself (cap 3, ≥1h quiet) so the admin does not approve each round. Listing crawls stay first; enrich never starves them.

## Scope (v1)

| In | Out |
| --- | --- |
| `jobs.unicef.org` only (same host gate as admin Enrich) | Workday / other orgs |
| Scheduler hook after `run_due` | External cron / chat loop |
| Env kill switch `BLANK_DESC_ENRICH_AUTOPILOT` (default off) | Cap 6 / shorter quiet without new WAF evidence |
| Fix: enrich **success** must not slide `next_run_at` | Changing listing frequency to “drive” enrich |

## Behaviour (every scheduler tick)

1. Normal `run_due` listing crawls first (unchanged).
2. Then `enrich_blank_due_once`:
   - Off unless `BLANK_DESC_ENRICH_AUTOPILOT` is truthy (`1` / `true` / `yes` / `on`).
   - Active UNICEF Sites source with ≥1 blank open job; skip when listing schedule is null or due (`next_run_at` null / ≤ now).
   - Skip if queued / locked / quiet / pending / deleted (reuse `_begin_enrich`).
   - Skip for `REFUSAL_WAIT` (24h) when the latest enrich log message contains `refused:` (WAF) — listing floor alone must not re-enable hourly enrich.
   - Skip (pause) when the last three fetch-finished enrich runs (`ok`/`warn`/`fail`) updated **0** while blanks remain; warn once per pause; admin Enrich or a fill clears the streak.
   - Else start one enrich via `start_manual_enrich_run` → `execute_enrich_run` (cap 3, update-only).
3. **Stop when:** no blanks; or WAF refuse (24h autopilot wait + listing floor); or zero-fill streak pause.

## Must-fix vs PR #355

| Topic | Rule |
| --- | --- |
| Quiet clock | From last `crawl_logs` age in `_acquire_enrich` (≥ `SITES_WAF_ENRICH_QUIET_SECONDS`) |
| Enrich success | Do **not** push `sources.next_run_at` (would starve listings under hourly autopilot) |
| Enrich refuse | Floor `next_run_at` by `REFUSAL_WAIT` (24h) only |
| Kill switch | Env off by default; enable on Render after merge + Live; paused source never selected |
| Lock / health | Still mutually exclusive with listing; enrich excluded from counting / health as today |
| Render free sleep | Progress only while the backend is awake (documented; no keep-alive in this PR) |

## Build shape (one PR)

1. Orchestrator: success floor no-op; `enrich_blank_due_once` + scheduler hook; env helper; zero-streak pause; enrich marks `_queued` while running.
2. Tests: env off; success floor no SQL; refuse floors; due/skip quiet / listing-queued / zero-streak pause; scheduler wires the hook.
3. Ledger + this plan **Building** → **Done** on merge records.
4. Independent review (scheduler + WAF).
5. After merge: user sets `BLANK_DESC_ENRICH_AUTOPILOT=1` on Render, confirms Live → one approve “autopilot on”; no per-round approve.
6. When blanks hit 0: records PR (fill counts + autopilot Done); then Workday descriptions.

## Scenarios

| # | Scenario | Expected |
| --- | --- | --- |
| 1 | Env unset / `0` | Autopilot returns `disabled`; no enrich |
| 2 | Env on; blanks; quiet met; listing not due | One enrich starts |
| 3 | Listing `next_run_at` due now | Candidate query excludes source; listing wins |
| 4 | Quiet window not met | `start_manual_enrich_run` → `quiet`; no start |
| 5 | Enrich success | `next_run_at` unchanged by floor helper |
| 6 | WAF refuse | 24h floor on listing `next_run_at`; autopilot also skips for 24h (`refused_wait`) |
| 7 | Three finished enrich runs with `updated=0` | Autopilot pauses with warn |
| 8 | Source paused / non-UNICEF | Not a candidate |
| 9 | Backend asleep (Render free) | No progress until wake; no fake keep-alive |

## Rejected

- Cap 6 / shorter quiet without new evidence  
- Autopilot for all orgs  
- External cron / chat loop  
- Sliding listing cadence on enrich success  

## After Live

1. User enables env + confirms Render Live.  
2. Separate approve: **autopilot on** (one time).  
3. Optional manual Enrich still allowed when quiet.  
4. When open UNICEF blanks = 0: records update; Workday description enrichment next (user order 4 December 2026).
