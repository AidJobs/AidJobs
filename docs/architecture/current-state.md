# AidJobs — current state

**Purpose:** One-page production reality for agents. Refresh when the tip, host, database, search, or catalogue facts change. Historical narrative lives under `ledger-archive/` (T7-01b); active handover is `progress-ledger.md` → **Now**.

**Last refreshed:** 26 December 2026 (after #609; repository tip from `origin/main`).

---

## Tip

| Field | Value |
| --- | --- |
| Repository tip (`origin/main`) | `3c2dcb82` — PR #609 (comment-only Amplify Git proof on `aidjobs-frontend-2`; both apps auto-deployed) |
| Prior tips | `222471e5` #608; `2a336fba` #607; `d286467c` #606 docs catch-up; `7bb01699` #605 docs catch-up; `ea83b571` #604 T6-26; `f74130f5` #602 T6-23; `cd540fef` #600 T2-08 PR2 |
| Healthz `git_sha` | `cd540fef` (Lightsail; #605–#609 changed no backend paths, so Lightsail did not redeploy). Check `GET /api/healthz` when backend paths change |
| Active handover | `progress-ledger.md` → **Now** only |
| History / W-index | `ledger-archive/`; `ledger-w-index.md` |
| Debt calendar | `debt-register.md` |
| Decisions index | `decisions.md` (D-1..D-18 pointers) |
| Tech-debt order | `technical-debt-plan.md` |

---

## Production

| Item | State |
| --- | --- |
| Backend host | AWS Lightsail Singapore 2 GB (`aidjobs-backend`, static IP `47.131.100.91`); Caddy TLS for `https://api.aidjobs.co`; uvicorn on loopback `:8000`; auto-deploy from `main` via `Deploy Lightsail` |
| Frontend | AWS Amplify Gen 3 app `aidjobs-frontend`, us-east-1, account `097040011453`, Amplify Pro (USD 20 a month, overage off). Canonical `https://www.aidjobs.co`; apex `aidjobs.co` 308 to www. Production tracks `main`; preview tracks `preview-tracking-disabled`. Live since 24 December 2026. **Amplify Git auto-deploy is working (restored).** The squash merge of #609 at 2026-12-25T19:44:37Z (26 December 01:14 IST) created production rows on both apps from Git with no console click: `aidjobs-frontend` deployment `zhly91w15e` (source `3c2dcb8`, deploy 01:16:03–01:16:15 IST), Active, serves www; `aidjobs-frontend-2` deployment `a3c6r81si0` (source `3c2dcb8`), Active. **History:** #605, #606 (docs) and #607 (one `next.config.js` comment) created no Amplify row. Git was reconnected 25 December 2026; #608 (one comment) still created no row (Result B). Spare app `aidjobs-frontend-2` was created 25 December 22:51 IST via console Create-and-Deploy of existing `main` (setup row `iy4aswnkgp` from `222471e` — not a push proof). No `main` push happened between app2 creation and #609; #609 (one comment) then auto-deployed both apps. **Cause of the recovery is not proved.** Reconnect did not fix it (#608 missed after it). Unproved candidates: creating app2 refreshed the shared Git connection, or AWS recovered the push path. The matching public report aws-amplifygen3/amplifygen3#162 is still open with no AWS reply. GitHub webhook deliveries for the GitHub App were not readable (sudo-protected). The repository has no repository webhook; Amplify uses the AWS Amplify Gen 3 GitHub App (installed on `AidJobs/AidJobs`) and one shared Git connection named `aidjobs`. **GitHub commit statuses stay empty even on successful Amplify deploys;** proof of a deploy is a new Amplify production row with the merged SHA, not a GitHub check. **Spare app2:** `aidjobs-frontend-2`, same repository, production tracks `main`, deploy-on-push on, PR previews off, no database, no custom domain (only `https://aidjobs-frontend-2.amplify.app`). DNS unchanged: www and apex stay only on `aidjobs-frontend`; do not move DNS to app2; app2 deletion stays parked until named. Both `*.amplify.app` hosts send `X-Robots-Tag: noindex, nofollow` and canonical `https://www.aidjobs.co` (checked 26 December 2026), so there is no duplicate-index issue. **No pause, no path skip:** Amplify Gen 3 has no pause and does not skip by path, so every `main` merge (docs-only, backend-only, website) rebuilds both apps while app2 auto-deploy stays on. The 21 December goal (notes-only and backend-only merges should not rebuild the website) stays open. Skip markers (`[skip ci]` etc.) exist but would also skip GitHub CI; do not use them. **Rejected (keep recorded):** pausing or disconnecting app2 to test the cause (would not prove it; risks the shared path); another reconnect; GitHub App uninstall/reinstall; a GitHub Actions deploy workflow; CLI/zip deploy from this machine; Business Support+ trial; Vercel fallback; region move. Vercel Git is disconnected; the unused Vercel project is kept only as the fallback until the owner decides to remove it. Render is **suspended** and unused |
| DNS | Spaceship. `www` CNAME `aidjobs-frontend.amplify.app`; apex A `3.173.23.204`; TTLs 1800. MX, SPF, Zoho, DKIM, Google and `api` records unchanged |
| Frontend checks (26 Dec 2026) | Live recheck: www 200, `Server: CloudFront`; apex 308 CloudFront to `https://www.aidjobs.co/`. Amplify console (read only): `aidjobs-frontend` `zhly91w15e` Active, Succeeded, source `3c2dcb8`; `aidjobs-frontend-2` `a3c6r81si0` Active, Succeeded, source `3c2dcb8`. On 24 December: www `index, follow`, no `X-Robots-Tag`; `/admin` `noindex, nofollow`. Owner signed in on www admin, opened one read-only page, and signed out. Owner confirmed mail send and receive |
| Health | 26 December live recheck: `GET https://api.aidjobs.co/api/healthz` → `status: ok`, `search_index: ready`, `git_sha` `cd540fef`. `/api/healthz` does **not** touch the database |
| DB liveness | `GET https://api.aidjobs.co/api/db/status` → `{"ok":true}` (through PgBouncer) |
| Brand | Hiring/talent **platform** for nonprofit / global development — not a “job board” (`brand-positioning.md`) |

**Do not trust** the old ledger **Current state** table cell that says **86 live sources** — that figure is stale. Source counts change with onboard/pause/delete; read admin or a read-only DB count when a number is required.

---

## Database

| Item | State |
| --- | --- |
| Engine | AWS Lightsail managed **PostgreSQL 17** (private), cutover **13 December 2026** (W-57) |
| App path | Backend role `aidjobs_app` via **PgBouncer** on the Lightsail server (session mode); verified TLS to RDS from PgBouncer |
| Checks / backups | `aidjobs_readonly` over SSH tunnel; weekly off-server dumps (T1-02 Phase B Done) |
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
- T6-05 ISR follow-up (#598): revalidate 21600 / sitemap 3600 live; 12h/48h after-measure still due.
- Catalogue revalidate log after the next catalogue change is still open.
- 20 December weekly dump and deletes are still open.
- Amplify Git auto-deploy is restored (#609) but the cause is unproved; watch every merge for a new production row with the squash SHA.
- `aidjobs-frontend-2` rebuilds on every `main` merge until its auto-deploy is turned off (pending owner decision).
- The 21 December skip-by-path goal (notes-only and backend-only merges should not rebuild the website) is still open.
- Vercel project removal is an owner decision later.
- Growth plan §7 international-first order is **on hold** (D-1); USA-first / tech-debt plan governs.
- Stale cells in `ledger-archive/current-state-legacy.md` (e.g. “86 live sources”) are superseded by this page.

---

## How to resume

1. This file.
2. `progress-ledger.md` → **### Now** only (then open W-IDs via `ledger-w-index.md`).
3. `technical-debt-plan.md` for package order; `decisions.md` for D-IDs.
)