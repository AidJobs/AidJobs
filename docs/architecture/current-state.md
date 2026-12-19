# AidJobs — current state

**Purpose:** One-page production reality for agents. Refresh when the tip, host, database, search, or catalogue facts change. Historical narrative lives under `ledger-archive/` (T7-01b); active handover is `progress-ledger.md` → **Now**.

**Last refreshed:** 20 December 2026 (after #596 T2-08 PR1; repository tip from `origin/main`).

---

## Tip

| Field | Value |
| --- | --- |
| Repository tip (`origin/main`) | `2424b7e7` — PR #596 (T2-08 PR1: empty `jobs.last_checked_at` / `link_status`; no probe backfill) |
| Prior tips | `7fc0ef46` #595 T8-03; `b8144d98` #598 T6-05 ISR quota; `2d2271e8` #591 T6-04; `4fb270d9` #590 T8-09/T8-10 |
| Healthz `git_sha` | Frontend/docs tip may lag Lightsail; check `GET /api/healthz` when backend paths change |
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
| Frontend | Vercel; canonical site `https://www.aidjobs.co` (apex → www). Render is **suspended** and unused |
| Health | `GET https://api.aidjobs.co/api/healthz` → `status: ok`, `search_index: ready`, `git_sha` as above. `/api/healthz` does **not** touch the database |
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
- T2-08 PR1 (#596): `jobs.last_checked_at` / `link_status` applied and empty (0/5381). Persist + admin review is PR2.
- T6-05 ISR follow-up (#598): revalidate 21600 / sitemap 3600 live; 12h/48h after-measure still due.
- Growth plan §7 international-first order is **on hold** (D-1); USA-first / tech-debt plan governs.
- Stale cells in `ledger-archive/current-state-legacy.md` (e.g. “86 live sources”) are superseded by this page.

---

## How to resume

1. This file.
2. `progress-ledger.md` → **### Now** only (then open W-IDs via `ledger-w-index.md`).
3. `technical-debt-plan.md` for package order; `decisions.md` for D-IDs.
)