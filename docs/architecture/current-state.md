# AidJobs — current state

**Purpose:** One-page production reality for agents. Refresh when the tip, host, database, search, or catalogue facts change. Historical narrative lives under `ledger-archive/` (T7-01b); active handover is `progress-ledger.md` → **Now**.

**Last refreshed:** 26 December 2026 (after #612, the Step 1 live server measure and the owner-approved tech-debt close-out plan; repository tip from `origin/main`).

---

## Tip

| Field | Value |
| --- | --- |
| Repository tip (`origin/main`) | `2b3c5d91` — PR #612 (docs catch-up after #611 + 20 December backup inventory); Amplify `aidjobs-frontend` row `hvrit098mi`, no app2 row |
| Prior tips | `37e3bb91` #611; `f4276029` #610; `3c2dcb82` #609; `222471e5` #608; `2a336fba` #607; `d286467c` #606 docs catch-up; `7bb01699` #605 docs catch-up; `ea83b571` #604 T6-26; `f74130f5` #602 T6-23; `cd540fef` #600 T2-08 PR2 |
| Healthz `git_sha` | `cd540fef` (Lightsail; #605–#612 changed no backend paths, so Lightsail did not redeploy). Check `GET /api/healthz` when backend paths change |
| Active handover | `progress-ledger.md` → **Now** only |
| History / W-index | `ledger-archive/`; `ledger-w-index.md` |
| Debt calendar | `debt-register.md` |
| Decisions index | `decisions.md` (D-1..D-18 pointers) |
| Tech-debt order | `technical-debt-plan.md`; close-out in execution: `td-closeout-plan-2026-12-26.md` (owner approved 26 December 2026; merge queue in its section 6) |

---

## Production

| Item | State |
| --- | --- |
| Backend host | AWS Lightsail Singapore 2 GB (`aidjobs-backend`, static IP `47.131.100.91`); Caddy TLS for `https://api.aidjobs.co`; uvicorn on loopback `:8000`; auto-deploy from `main` via `Deploy Lightsail`. Step 1 live measure (26 December 2026, read-only): two backend programs fit on this 2 GB server, with about 1 GB to spare today and about 500 MB at 25,000 jobs (estimate; synthetic test P-1 confirms). Owner decision 26 December 2026: keep Lightsail Small 2 GB (USD 12 a month); fallback Medium 4 GB (USD 24 a month) only if P-1 says so (`td-closeout-plan-2026-12-26.md`) |
| Frontend | AWS Amplify Gen 3 app `aidjobs-frontend`, us-east-1, account `097040011453`, Amplify Pro (USD 20 a month, overage off). Canonical `https://www.aidjobs.co`; apex `aidjobs.co` 308 to www. Production tracks `main`; preview tracks `preview-tracking-disabled`. Live since 24 December 2026. **Amplify Git auto-deploy is working (restored; four merges in a row).** The squash merge of #612 (docs-only) created `aidjobs-frontend` production row `hvrit098mi` (source `2b3c5d9`) and no row on `aidjobs-frontend-2`. The squash merge of #611 (docs-only) at 2026-12-26T08:20:29Z (13:50 IST) created `aidjobs-frontend` deployment `ks8g2b56cv` (source `37e3bb9`, 36 s), Active, serves www, and created **no** row on `aidjobs-frontend-2` (newest still `e8jhzwitd5`) — the first merge after the app2 change, so deploy-on-push off is proven (control-room console read, 26 December 2026). The squash merge of #609 at 2026-12-25T19:44:37Z (26 December 01:14 IST) created production rows on both apps from Git with no console click: `aidjobs-frontend` deployment `zhly91w15e` (source `3c2dcb8`, deploy 01:16:03–01:16:15 IST), Active; `aidjobs-frontend-2` deployment `a3c6r81si0` (source `3c2dcb8`), Active. The squash merge of #610 (docs-only) at 2026-12-26T07:22:04Z (12:52 IST) did the same: `aidjobs-frontend` `1w2y39viow` (source `f427602`, 12:52:55–12:53:21 IST), Active, serves www; `aidjobs-frontend-2` `e8jhzwitd5` (source `f427602`, 12:52:39–12:52:47 IST), Active. **History:** #605, #606 (docs) and #607 (one `next.config.js` comment) created no Amplify row. Git was reconnected 25 December 2026; #608 (one comment) still created no row (Result B). Spare app `aidjobs-frontend-2` was created 25 December 22:51 IST via console Create-and-Deploy of existing `main` (setup row `iy4aswnkgp` from `222471e` — not a push proof). No `main` push happened between app2 creation and #609; #609 (one comment) then auto-deployed both apps. **Cause of the recovery is not proved.** Reconnect did not fix it (#608 missed after it). Unproved candidates: creating app2 refreshed the shared Git connection, or AWS recovered the push path. The matching public report aws-amplifygen3/amplifygen3#162 is still open with no AWS reply. GitHub webhook deliveries for the GitHub App were not readable (sudo-protected). The repository has no repository webhook; Amplify uses the AWS Amplify Gen 3 GitHub App (installed on `AidJobs/AidJobs`) and one shared Git connection named `aidjobs`. **GitHub commit statuses stay empty even on successful Amplify deploys;** proof of a deploy is a new Amplify production row with the merged SHA, not a GitHub check. **Spare app2:** `aidjobs-frontend-2`, same repository, Git stays connected, production tracks `main`, **deploy-on-push off since 26 December 2026 (13:24 IST)**, PR previews off, no database, no custom domain (only `https://aidjobs-frontend-2.amplify.app`, which keeps serving its last deployment `e8jhzwitd5`). The change was one command run from this machine: `aws amplifygen3 env edit --app aidjobs-frontend-2 --env production --deploy-on-push disable --region us-east-1 --profile aidjobs-amplify-preview`. Before: both apps `BranchMatchPatterns` `["main"]`, `DeploymentTriggerEvents` `["PUSH"]`. After: app2 `["main"]` / `[]`; the full `aidjobs-frontend` `env get` output was byte-identical before and after (`["main"]` / `["PUSH"]`). Re-enable (only if the owner names it): the same command with `--deploy-on-push enable`. Only `aidjobs-frontend` auto-deploys on merge now. **AWS CLI on this machine:** AWS CLI 2.44.2 at `%LOCALAPPDATA%\Programs\Amazon\AWSCLIV2\aws.exe` (not on PATH; call it by full path). Profile `aidjobs-amplify-preview` (region us-east-1) signs in with `aws login` (short-lived console credentials) and can run `amplifygen3` commands after login; on 26 December the owner chose to sign it in as the account root user (the profile was previously the IAM user `aidjobs-amplify-preview`, whose session had expired). **The root session was signed out by the control room on 26 December 2026** (`aws logout --profile aidjobs-amplify-preview`; `aws sts get-caller-identity` then failed with "Unable to load a existing login session"), so the CLI has no Amplify access until someone signs in again. **Recommendation (parked until the owner names it):** give the IAM user `aidjobs-amplify-preview` the Amplify Gen 3 permissions it needs, so CLI work does not use the root user. Profile `aws-startup-advisor` has no Amplify Gen 3 access. The AWS console does not load in the agent's automated browser ("Unable to load content"), so console reads are the owner's or the control room's. CloudShell in this account was blocked on 26 December (account verification in progress). DNS unchanged: www and apex stay only on `aidjobs-frontend`; do not move DNS to app2; app2 deletion stays parked until named. Both `*.amplify.app` hosts send `X-Robots-Tag: noindex, nofollow` and canonical `https://www.aidjobs.co` (checked 26 December 2026), so there is no duplicate-index issue. **No pause, no path skip:** Amplify Gen 3 has no pause and does not skip by path, so every `main` merge (docs-only, backend-only, website) rebuilds `aidjobs-frontend`. The 21 December goal (notes-only and backend-only merges should not rebuild the website) stays open. Skip markers (`[skip ci]` etc.) exist but would also skip GitHub CI; do not use them. **Rejected (keep recorded):** pausing or disconnecting app2 to test the cause (would not prove it; risks the shared path); another reconnect; GitHub App uninstall/reinstall; a GitHub Actions deploy workflow; CLI/zip deploy from this machine (the 26 December CLI use changed one app2 setting and deployed nothing); Business Support+ trial; Vercel fallback; region move. Vercel Git is disconnected; the unused Vercel project is kept only as the fallback until the owner decides to remove it. Render is **suspended** and unused |
| DNS | Spaceship. `www` CNAME `aidjobs-frontend.amplify.app`; apex A `3.173.23.204`; TTLs 1800. MX, SPF, Zoho, DKIM, Google and `api` records unchanged |
| Frontend checks (26 Dec 2026) | Live recheck after #612 (20:40 IST): www 200, `Server: CloudFront`; apex 308 to `https://www.aidjobs.co/`. Amplify cache check (Step 1): pages are prerendered with `s-maxage=21600` and served from Amplify's stored copy; CloudFront shows no edge Hit. Live recheck after #611 (15:20 IST): www 200, `Server: CloudFront`; apex 308 to `https://www.aidjobs.co/`; both `*.amplify.app` URLs 200 with `X-Robots-Tag: noindex, nofollow`. Amplify (control-room read): `aidjobs-frontend` `ks8g2b56cv` Active, source `37e3bb9`; `aidjobs-frontend-2` newest still `e8jhzwitd5` (source `f427602`). On 24 December: www `index, follow`, no `X-Robots-Tag`; `/admin` `noindex, nofollow`. Owner signed in on www admin, opened one read-only page, and signed out. Owner confirmed mail send and receive |
| Health | 26 December live recheck (after #612, 20:40 IST): `GET https://api.aidjobs.co/api/healthz` → `status: ok`, `search_index: ready`, `git_sha` `cd540fef`. `/api/healthz` does **not** touch the database |
| DB liveness | `GET https://api.aidjobs.co/api/db/status` → `{"ok":true}` (through PgBouncer) |
| Brand | Hiring/talent **platform** for nonprofit / global development — not a “job board” (`brand-positioning.md`) |

**Do not trust** the old ledger **Current state** table cell that says **86 live sources** — that figure is stale. Source counts change with onboard/pause/delete; read admin or a read-only DB count when a number is required.

---

## Database

| Item | State |
| --- | --- |
| Engine | AWS Lightsail managed **PostgreSQL 17** (private), cutover **13 December 2026** (W-57) |
| App path | Backend role `aidjobs_app` via **PgBouncer** on the Lightsail server (session mode); verified TLS to RDS from PgBouncer |
| Checks / backups | `aidjobs_readonly` over SSH tunnel; weekly off-server dumps (T1-02 Phase B Done). Newest: `aidjobs-aws-20261220-214319.dump` (8,771,261 bytes) locally and in S3 `aidjobs-db-backups`; daily age check OK through 26 December. Scheduled weekly task (Sundays 10:00 IST) has not yet had a successful run — 20 December failed on a busy port 15432 |
| Former Supabase | **Paused**, kept aside, not used by the site; deletion needs separate approval |

---

## Search

| Item | State |
| --- | --- |
| Public search | **In-memory** open-job index (catalogue rebuild), PostgreSQL authoritative |
| Healthz | `search_index: ready` when the index is loaded |
| Meilisearch | **Removed** from production (T3-04, 17 Dec 2026). Dead client code may remain until a later deletion PR |

---

## Catalogue and hubs (post–Gate 8)

Recorded after Gate 8 FK + Slice D path and catalogue rebuild **17 December 2026** ~19:19–19:21 UTC (`catalogue_rebuild` ok; title_facts / public_search_index ~2453 open; landings ~316; ~86.5s):

| Metric | Value | Notes |
| --- | --- | --- |
| N (open US under EIN-verified orgs) | **385** at rebuild | Public `/hubs/nonprofit` showed **385 open** then |
| M (EIN-verified organisations) | **58** | Slice C apply; cohort rule requires verified EIN |
| Live hub check (18 Dec 2026) | `/hubs/nonprofit` showed **387 open** | Drift after crawls is expected; do not hard-code without re-check |

UN / Edify / Project Hope are **absent** from the EIN-verified nonprofit hub cohort (by design under D-5 / Slice D).

---

## Known gaps (short)

- Historical ledger body is under `ledger-archive/` (T7-01b Done). Debt calendar / P0–P1 queue: `debt-register.md` (T7-03).
- T2-08 PR2 (#600, Lightsail `cd540fef`): persist `last_checked_at` / `link_status` and admin review.
- T6-05 ISR follow-up (#598): revalidate 21600 / sitemap 3600 live; the 12h/48h after-measure is **closed** (26 December 2026), replaced by the Amplify cache check (prerendered with `s-maxage=21600`, served from Amplify's stored copy, no CloudFront edge Hit). The catalogue revalidate hook is **found and working** (361 of 362 calls answered 200), which closes the "revalidate log after the next catalogue change" leftover.
- Live faults found by the Step 1 measure (26 December 2026), each with a close-out fix: the daily crawl-health mail is refused (HTTP 403) every day since at least 19 December (INV-1 read-only investigation, then Q-4); the paused-source retry fails on every scheduler loop with `uuid = text` (Q-2); the website's own server requests were refused 138 times with 429 (Q-1). Plan: `td-closeout-plan-2026-12-26.md`.
- 20 December obligation: server temp copies deleted 20 December (owner-approved; only the deliberate PgBouncer rollback `.env` backup and a 92-byte `/tmp/hz.json` remain). The 20 December dump and its S3 copy exist (manual rerun 21:43 IST), but the scheduled weekly run failed that day (local port 15432 busy), so the first **scheduled** weekly backup is still unconfirmed — check after Sunday 27 December 10:00 IST (`debt-register.md`).
- Amplify Git auto-deploy is restored (#609, #610, #611, #612) but the cause is unproved; watch every merge for a new production row with the squash SHA on `aidjobs-frontend`.
- `aidjobs-frontend-2` deploy-on-push is off (26 December 2026) and proven by #611 and #612 (no app2 row); keep checking that merges create no app2 row.
- The AWS CLI profile `aidjobs-amplify-preview` is signed out (root session ended 26 December 2026); giving the IAM user Amplify Gen 3 permissions is parked until the owner names it.
- The 21 December skip-by-path goal (notes-only and backend-only merges should not rebuild the website) is still open.
- Vercel project removal is an owner decision later.
- Growth plan §7 international-first order is **on hold** (D-1); USA-first / tech-debt plan governs.
- Stale cells in `ledger-archive/current-state-legacy.md` (e.g. “86 live sources”) are superseded by this page.

---

## How to resume

1. This file.
2. `progress-ledger.md` → **### Now** only (then open W-IDs via `ledger-w-index.md`).
3. `td-closeout-plan-2026-12-26.md` for the current close-out waves and merge queue; `technical-debt-plan.md` for package detail; `decisions.md` for D-IDs.
)