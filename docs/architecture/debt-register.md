# AidJobs — active debt register

**Purpose:** Operational front matter for open tech debt. Package design and full T-ID essays stay in `technical-debt-plan.md`. Agents and the owner open **this file** for the monthly calendar and P0/P1 queue.

**Last refreshed:** 26 December 2026 (after #611 and the 20 December backup inventory). Repository tip when written: `37e3bb91` (PR #611; prior #610 `f4276029`, #609 `3c2dcb82`, #608 `222471e5`, #607 `2a336fba`, #606 `d286467c`, #605 `7bb01699`, #604 T6-26 `ea83b571`, #602 T6-23 `f74130f5`, #600 T2-08 PR2 `cd540fef`). #605–#611 changed no backend paths; healthz `git_sha` stays `cd540fef`. Live Amplify production is `ks8g2b56cv` (#611, `37e3bb9`). Amplify Git auto-deploy is restored (#609, #610, #611); cause unproved. `aidjobs-frontend-2` is a spare app (no domain) with deploy-on-push off since 26 December 2026, proven by #611 (no app2 row). **20 Dec obligation:** server temp copies deleted 20 December (owner-approved); the 20 December dump and its S3 copy exist, but the **scheduled** weekly run failed that day, so the first scheduled weekly backup is still unconfirmed (next run Sunday 27 December 10:00 IST).

---

## Open P0 / P1 queue

Statuses: **Open** / **Building** / **Done**. Tip pointer: `current-state.md` + slim `progress-ledger.md` → **Now**. Full package text: `technical-debt-plan.md`.

| T-ID | Pri | Status | Note |
| --- | --- | --- | --- |
| T1-01 | P0 | Open | Deploy gate / rollback — **Deferred** (owner); do not start until named |
| T2-08 | P1 | Done | PR1 #596 `2424b7e7` (empty columns). PR2 persist + admin review — #600 `cd540fef`. Lightsail healthz `git_sha` `cd540fef` |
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
| T6-23 | P1 | Done | ISR caching close-out — #602 `f74130f5` |
| T6-26 | P1 | Done | Amplify Gen 3 host support and live www cutover — #604 `ea83b571`. D-12 replaced 24 December 2026; auto-deploy restored 26 Dec 2026 (#609) |

Other open P1/P2 rows remain in the TD plan tables; promote into this queue when they become Next.

---

## Accepted risks (with expiry)

| Risk | Acceptance | Expiry / next review | Action if expired |
| --- | --- | --- | --- |
| Dev-tool Dependabot advisories (`deepmerge`, `glob`, `minimatch` / related dismissals) | Accepted for development-only tools; monthly check via Dependency audit | **1 Feb 2027** renew or end | Reopen alerts; propose bump plan |
| Amplify Pro usage (USD 20 a month, overage off) | Production frontend on Amplify Gen 3 (D-12, 24 December 2026). Watch CDN and compute on the monthly review | Monthly | If usage approaches a Pro limit, report to the owner before any plan change |
| Unused Vercel project kept as fallback | Owner decision later; Git disconnected | Until the owner decides | Remove only with a separate approval |
| Four tables excluded from weekly DB backup | Explicit T1-02 decision | Review with restore runbook / next backup audit | Revisit exclusion list |
| T1-01 deploy hardening deferred | Owner deferral | Until control room names T1-01 | Build only when approved |

---

## Dated obligations

| Date | Item | Window | Next review |
| --- | --- | --- | --- |
| **20 Dec 2026** | Delete server temp backup copies | **Done 20 Dec 2026** (~22:55 IST, owner approve phrase "Approve delete 20 Dec server temp backup copies (keep …)"). Deleted and verified gone: `~/aidjobs-pre-cutover-20261213T095247Z.dump`; `~/env-backup-before-{aws-20261213T095247Z, rename-20261213T131918Z, tls-20261213T144051Z, tidy-20261213T183915Z, migrate-url-20261216T153642Z, migrate-url-direct-20261216T163621Z}`; `~/aws-db-copy-aidjobs.log`; `~/aws-cutover-20261213T095247Z.log`; `/tmp/aidjobs-cat-rebuild.log`; `/tmp/aidjobs-cat-rebuild2.log`. Local copies (weekly dumps, `db-backups\aidjobs-pre-cutover-20261213T095247Z.dump` 7,304,370 bytes) kept. Read-only re-inventory 26 Dec 2026: only `~/env-backup-before-pgbouncer-20261213T160752Z` (3,290 bytes, mode 600; **kept on purpose** — `infra/pgbouncer/rollback-pgbouncer.sh` restores the oldest `env-backup-before-pgbouncer-*`) and `/tmp/hz.json` (92 bytes, a 16 Dec healthz response) remain; `df -h /` 5.9 G of 58 G used (11%) | Any further host delete needs its own approve naming exact paths |
| **20 Dec 2026** | Confirm first weekly backup | **Open — scheduled run not yet proven.** 26 Dec 2026 read-only inventory: local `aidjobs-aws-20261220-214319.dump` (8,771,261 bytes; `pg_restore --list` has `TABLE DATA public jobs` and `public sources`, 317 listed entries / header 322) and matching S3 object `aidjobs-db-backups/aidjobs-aws-20261220-214319.dump` (same size, 2026-12-20T16:14:15Z). But task "AidJobs weekly AWS database backup" last result **1**: the scheduled run at 12:31 IST failed (`FAIL local port 15432 is already in use`; alert emailed); the good dump came from a manual rerun at 21:43 IST. Daily age check: last result 0, `CHECK OK` every day 21–26 Dec | After Sunday 27 Dec 10:00 IST: task last result 0, a new `aidjobs-aws-20261227-*.dump` with jobs/sources, and its S3 object. Keep port 15432 free and the PC on and signed in around 10:00 (the task does not wake the PC) |
| ~10 Jan 2027 | Propose deleting paused Supabase (needs separate approval) | Reminder | Reminder only — do not delete without approve |
| January 2027 | First AWS invoice check | Reminder | First working session of January |
| 1 Feb 2027 | Renew or end accepted dev-tool advisories | Accepted-risk expiry | Monthly checklist + Dependency audit |
| Later | Remove the unused Vercel project (D-12 fallback) | Owner decision later | Do not remove without a separate approval |
| Later | IAM permissions for the CLI profile: give IAM user `aidjobs-amplify-preview` the Amplify Gen 3 permissions it needs so CLI work does not use the root user (root session signed out 26 Dec 2026) | Parked until the owner names it | Recommendation only |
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
4. **Amplify usage** — Pro limits vs traffic (D-12). Note the unused Vercel project only as the kept fallback.
5. **Dated obligations** — any row in the table above that is past-due or due this month.
6. **Open P0/P1 queue** — update Status column; point Next at control-room Now tip.
7. **Snapshots** — D-11 automatic snapshots still on for `aidjobs-backend` (keep 7).

Ledger **Now** tip should only say “calendar → `debt-register.md`” rather than repeating these rows.
