# AidJobs — active debt register

**Purpose:** Operational front matter for open tech debt. Package design and full T-ID essays stay in `technical-debt-plan.md`. Agents and the owner open **this file** for the monthly calendar and P0/P1 queue.

**Last refreshed:** 20 December 2026 (after #596 T2-08 PR1). Live tip when written: `2424b7e7` (PR #596 T2-08 PR1; prior #595 T8-03 `7fc0ef46`, #598 T6-05 ISR quota `b8144d98`).

---

## Open P0 / P1 queue

Statuses: **Open** / **Building** / **Done**. Tip pointer: `current-state.md` + slim `progress-ledger.md` → **Now**. Full package text: `technical-debt-plan.md`.

| T-ID | Pri | Status | Note |
| --- | --- | --- | --- |
| T1-01 | P0 | Open | Deploy gate / rollback — **Deferred** (owner); do not start until named |
| T2-08 | P1 | Open | PR1 DDL applied — #596 `2424b7e7`: `jobs.last_checked_at` / `link_status` exist and stay empty (0/5381; no probe backfill). **PR2 persist + admin review still open** (unstarted until this docs merge unless the control room says otherwise) |
| T8-03 / T6-08 | P1 | Done | Deleted unused public AI search routes — #595 `7fc0ef46`. Live: parse/autocomplete **404**; facets kept |
| T6-05 follow-up | P0 ops | Done | ISR / Hobby write quota — #598 `b8144d98`: revalidate **21600** / sitemap **3600** + catalogue hook live. **12h/48h after-measure still due** |
| T6-04 | P1 | Done | Visitor vs edge rate limits (app-first) — #591 `2d2271e8`. Caddy untouched / not in that PR |
| T8-09 / T8-10 | P2 | Done | Feedparser bytes + apply_url http(s) allowlist — #590 `4fb270d9` |
| T2-09 | P1 | Done | Slice A: field / detection / score harness — #585 `0b5eba2c` (**no** public Remote UX). **Still queued (separate approve):** D-18 visible UI + production `work_modality` backfill/export |
| T1-03 | P0 | Done | Phase A: bootstrap + template — #586 `b5a76dbd`. Throwaway prove still gated (own approve before any resource) |
| T6-03 | P1 | Done | Landing catalogue warming 503 + Retry-After — #584 `d579f51a` |
| T2-06 | P1 | Done | Source empty / sharp drop / infra vs source / paused retry — #579 `ce8f0019`; migrate `t206_consecutive_empty` applied; pending_active=[] |
| T2-07 | P1 | Done | D-8 identity safeguards (count de-dupe, mail rate, add-source warn) — #578 `2a6a4c45` |
| T7-03 | P1 | Done | This register (sibling file + TD pointer) |
| T7-01 | P1 | Done | T7-01a stubs (#570); T7-01b archive + W-index (#574 `7dd0fbbf`) |
| T7-02 | P1 | Done | Decisions in official docs (#546) |
| T2-01 | P0 | Done | Open-job parity + `contracts/open_job.py` |
| T2-02 | P0 | Done | D-7 stale-job backstop (W-69 / W-72) |
| T2-03 | P1 | Done | Catalogue rebuild after daily expiry (#567) |
| T2-04 | P0 | Done | `us_state` path + apply |
| T2-05 | P0 | Done | Nonprofit / EIN / Gate 8 path + catalogue N/M |
| T1-02 | P0 | Done | Backup alerts + Phase B drill (hosted drill Done 17 Dec) |
| T1-04 | P0 | Done | Schema baseline |
| T1-05 | P1 | Done | Migration runner |
| T1-06 | P1 | Done | CI test-list guard |
| T1-07 / T1-08 | P1 | Done | Frontend typecheck / stub build / goldens (#568–#569) |
| T6-06 | P1 | Done | Sitemap feed + index (#571–#572) |

Other open P1/P2 rows remain in the TD plan tables; promote into this queue when they become Next.

---

## Accepted risks (with expiry)

| Risk | Acceptance | Expiry / next review | Action if expired |
| --- | --- | --- | --- |
| Dev-tool Dependabot advisories (`deepmerge`, `glob`, `minimatch` / related dismissals) | Accepted for development-only tools; monthly check via Dependency audit | **1 Feb 2027** renew or end | Reopen alerts; propose bump plan |
| Vercel **Hobby** plan (non-commercial; usage limits) | Stay Hobby for now (D-12); usage alert; decide Hobby/Pro vs AWS | **~14 Feb 2027** (after January AWS invoice + real traffic) | Decide Pro vs AWS; Pro before sponsored listings |
| Four tables excluded from weekly DB backup | Explicit T1-02 decision | Review with restore runbook / next backup audit | Revisit exclusion list |
| T1-01 deploy hardening deferred | Owner deferral | Until control room names T1-01 | Build only when approved |

---

## Dated obligations

| Date | Item | Window | Next review |
| --- | --- | --- | --- |
| **20 Dec 2026** | Delete server temp backup copies; confirm first weekly backup | **Due / open until verified** (weekly dump confirm after ~10:00 IST) | Inventory (read-only) then owner-approve deletes |
| ~10 Jan 2027 | Propose deleting paused Supabase (needs separate approval) | Reminder | Reminder only — do not delete without approve |
| January 2027 | First AWS invoice check | Reminder | First working session of January |
| 1 Feb 2027 | Renew or end accepted dev-tool advisories | Accepted-risk expiry | Monthly checklist + Dependency audit |
| ~14 Feb 2027 | Vercel Hobby/Pro vs AWS (D-12) | Decision due | After January invoice + traffic |
| 2 Oct 2027 | AWS credits slice (~$116.53) + Python 3.11 EOL window | Far calendar | Mid-2027 planning |
| 17 Jan 2028 | Paused Supabase no longer resumable | Far calendar | Before this date if keeping data |
| 31 Oct 2028 | Activate $1,000 credit expires | Far calendar | Track in AWS console |

Past calendar rows that are Done (e.g. 15 Dec live 404 check) stay in the TD plan Part 7 table; not repeated here.

---

## Monthly review checklist

First working session of each month (owner + agent):

1. **Dependabot / accepted risks** — latest weekly Dependency audit + dismissed alerts; record date; reopen if a trigger fires (through 1 Feb 2027).
2. **AWS invoice / credits** — spend vs Activate balance; note unusual lines.
3. **Backup age** — weekly off-server dump present and not stale; S3 / local second copy as configured in T1-02.
4. **Vercel usage** — Hobby limits vs traffic (feeds D-12).
5. **Dated obligations** — any row in the table above that is past-due or due this month.
6. **Open P0/P1 queue** — update Status column; point Next at control-room Now tip.
7. **Snapshots** — D-11 automatic snapshots still on for `aidjobs-backend` (keep 7).

Ledger **Now** tip should only say “calendar → `debt-register.md`” rather than repeating these rows.
