# AidJobs — current state

**Purpose:** One-page production reality for agents. Refresh when the tip, host, database, search, or catalogue facts change. Historical narrative lives under `ledger-archive/` (T7-01b); active handover is `progress-ledger.md` → **Now**.

**Last refreshed:** 24 December 2026 (after #605 docs catch-up; repository tip from `origin/main`).

---

## Tip

| Field | Value |
| --- | --- |
| Repository tip (`origin/main`) | `7bb01699` — PR #605 (docs catch-up after #604) |
| Prior tips | `ea83b571` #604 T6-26; `f74130f5` #602 T6-23; `cd540fef` #600 T2-08 PR2; `e0b6e642` #599 docs catch-up |
| Healthz `git_sha` | `cd540fef` (Lightsail; #605 was docs-only and did not redeploy Lightsail). Check `GET /api/healthz` when backend paths change |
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
| Frontend | AWS Amplify Gen 3 app `aidjobs-frontend`, us-east-1, account `097040011453`, Amplify Pro (USD 20 a month, overage off). Canonical `https://www.aidjobs.co`; apex `aidjobs.co` 308 to www. Production tracks `main`; preview tracks `preview-tracking-disabled`. Live since 24 December 2026. Amplify production is still #604 deployment `ir6uu1xng6` from `ea83b571`. #605 produced no Amplify deployment even though the GitHub app allows `AidJobs/AidJobs`, Amplify Git is connected to `https://github.com/AidJobs/AidJobs`, production tracks `main`, and deploy-on-push is on. Do not republish #605 for the live site. Auto-deploy is unproved until a later `main` push creates an Amplify deployment. 21 December goal: notes-only and backend-only merges should not rebuild the website; Amplify Gen 3 does not currently skip those merges by path. Vercel Git is disconnected; the unused Vercel project is kept only as the fallback until the owner decides to remove it. Render is **suspended** and unused |
| DNS | Spaceship. `www` CNAME `aidjobs-frontend.amplify.app`; apex A `3.173.23.204`; TTLs 1800. MX, SPF, Zoho, DKIM, Google and `api` records unchanged |
| Frontend checks (24 Dec 2026) | Live recheck: www 200, `Server: CloudFront`; apex 308 CloudFront to www. Earlier the same day: www `index, follow`, no `X-Robots-Tag`; `/admin` `noindex, nofollow`. Owner signed in on www admin, opened one read-only page, and signed out. Owner confirmed mail send and receive |
| Health | 24 December live recheck: `GET https://api.aidjobs.co/api/healthz` → `status: ok`, `search_index: ready`, `git_sha` `cd540fef`. `/api/healthz` does **not** touch the database |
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
- #605 produced no Amplify deployment. Auto-deploy is unproved until a later `main` push creates one. Do not republish #605. A website-file merge must not be treated as safe until auto-deploy is proved.
- Vercel project removal is an owner decision later.
- Growth plan §7 international-first order is **on hold** (D-1); USA-first / tech-debt plan governs.
- Stale cells in `ledger-archive/current-state-legacy.md` (e.g. “86 live sources”) are superseded by this page.

---

## How to resume

1. This file.
2. `progress-ledger.md` → **### Now** only (then open W-IDs via `ledger-w-index.md`).
3. `technical-debt-plan.md` for package order; `decisions.md` for D-IDs.
)