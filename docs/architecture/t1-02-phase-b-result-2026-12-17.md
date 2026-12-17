# T1-02 Phase B result — 17 December 2026

**Agent A / execution chat. Create, restore, and same-day delete completed (owner confirmed `aidjobs-restore-drill deleted`).**

Owner phrase: `Approve create throwaway Lightsail DB aidjobs-restore-drill (Phase B)`. Later: `drill created` then connection details supplied for restore. Delete confirmed by owner in console.

Follows `docs/runbooks/restore-database.md` Phase B and readiness note `docs/architecture/t1-02-phase-b-readiness-2026-12-17.md`.

---

## Outcome

| Criterion | Result |
|---|---|
| Throwaway DB `aidjobs-restore-drill` created | **Yes** (owner in Lightsail console, Singapore) |
| Name ≠ `aidjobs-db` | **Yes** |
| Engine / plan | PostgreSQL **17.12**, Standard **1 GB**, 40 GB SSD, **private**, Zone A |
| Dump used | `aidjobs-aws-20261213-195838.dump` (7,080,402 bytes; S3 copy previously verified) |
| scp to production server | **56.5 s** → `/tmp/…dump` (removed after restore) |
| Restore wall clock (server → throwaway) | **~1 s** reported by `date` around `pg_restore` (wrapper ~4.9 s including `CREATE DATABASE`); 33 ignored errors = missing Supabase roles/policies (`anon` / `authenticated` / `service_role` / `auth` schema) — **data OK** |
| jobs / sources counts | **4,616** / **143** (matches Phase A local drill) |
| Personal tables (`users`, `payments`, `find_earn_*`) | **ABSENT** (weekly dump excludes them by design) |
| Logical DB name used for restore | **`aidjobs_restore_drill`** (created on the instance). Instance defaults also include `dbmaster` and `postgres`. **Username** is `dbmasteruser` (not a database name). |
| Production `aidjobs-db` / backend `.env` | **Untouched**. Healthz after restore: `ok`, `git_sha` `7c55a633`, `search_index` ready |
| Throwaway deleted same day | **Yes** (owner confirmed 17 Dec; Cursor Lightsail SPA could not load for agent delete) |
| Approx cost | ~**$0.02–$0.05** if deleted within ~1–2 hours of create (~$0.021/h) |

**No production crawl, reindex, or jobs write.** Password was used only for the restore session and was not written into this document.

---

## Naming note (for the owner)

| What | Value |
|---|---|
| Lightsail **instance** name | `aidjobs-restore-drill` |
| Master **user** name | `dbmasteruser` |
| Default DBs on a new Lightsail Postgres | `dbmaster`, `postgres` (+ `rdsadmin` internal) |
| DB we restored into | `aidjobs_restore_drill` (created for the drill) |

---

## W-64 paste

**T1-02 Phase B (17 December 2026):** Owner created throwaway Lightsail Postgres `aidjobs-restore-drill` (Singapore, Standard 1 GB, private, PG 17.12). Weekly dump `aidjobs-aws-20261213-195838.dump` scp’d to production server (~56.5 s), restored into logical DB `aidjobs_restore_drill` (~1 s restore wall; ignored RLS/role errors from Supabase-era policies). Counts **4,616 jobs / 143 sources**; personal tables absent. Production healthz unchanged (`7c55a633`). Throwaway deleted same day (owner). Cost note ~hourly prorate only.

---

## Delete

Owner deleted `aidjobs-restore-drill` in Lightsail console (17 Dec). Agent could not complete the click: Cursor embedded browser reached Lightsail Singapore but the SPA returned **Unable to load content** (cookie/content load failure); desktop Chrome had the drill open and was used by the owner instead.
