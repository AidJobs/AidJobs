# T1-02 Phase B readiness — 17 December 2026

**Agent C (execution chat). Readiness only. No Lightsail/AWS database was created.**

Follows `docs/runbooks/restore-database.md` Phase B. Related: ledger W-64; `scripts/backup-aws-db.ps1`; technical-debt plan T1-02.

---

## STOP — do not create yet

**Creating the throwaway Lightsail database is not approved by this note.**

Phase B spends credit until the instance is deleted. Do **not** overwrite `aidjobs-db`. Do **not** point production at a scratch database. Do **not** leave a throwaway DB overnight.

**Owner approval phrase (reply exactly this in the parent / execution chat to authorize create):**

```text
Approve create throwaway Lightsail DB aidjobs-restore-drill (Phase B)
```

Until that exact phrase is given, stop here.

---

## Evidence verified (17 December 2026)

### Weekly dump (local) — Verified

| Item | Value |
|---|---|
| Directory | `C:\Users\DELL\aidjobs-backups\weekly\` |
| Newest dump | `aidjobs-aws-20261213-195838.dump` |
| Size | 7,080,402 bytes |
| Local mtime | 13 December 2026, 19:59 |
| `pg_restore --list` | Contains `TABLE DATA public jobs` and `TABLE DATA public sources` |
| Age-check log | 17 Dec 12:21 — `CHECK OK` age ~88 h (under 8-day limit) |

Also present locally (older same day): `aidjobs-aws-20261213-194115.dump`, `aidjobs-aws-20261213-154303.dump`.

### S3 second copy — Verified

| Item | Value |
|---|---|
| Bucket | `aidjobs-db-backups` (Singapore / `ap-southeast-1`) |
| Object | `aidjobs-aws-20261213-195838.dump` |
| Size | 7,080,402 (matches local) |
| Last modified (S3) | 2026-12-15T09:35:52.000Z |
| How checked | SigV4 `ListObjectsV2` with vault put-only user (object names/sizes only; no secrets printed) |

Vault names present in `AidJobsLocal` (values not printed): `AIDJOBS_BACKUP_S3_BUCKET`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`. Optional `AIDJOBS_BACKUP_S3_REGION` not set (script default `ap-southeast-1`).

### Scheduled tasks — Verified

Both Ready, Interactive logon: **AidJobs weekly AWS database backup**, **AidJobs daily backup age check**.

### Phase A precedent — Recorded (runbook / W-64)

Same dump restored locally 15 December 2026: **4,616 jobs, 143 sources**, personal tables **0**, ~**36 s**; DB dropped.

### Soft note (not a create blocker)

No newer Sunday dump after 13 December yet (next scheduled Sunday was 14 December; age check still OK). Phase B can use the verified 13 December dump + S3 copy. Optional before create: run one fresh weekly backup if the owner wants a more recent restore target.

---

## Cost estimate (runbook size)

Runbook Phase B: **new** managed PostgreSQL **17**, **Standard 1 GB**, private, throwaway name (e.g. `aidjobs-restore-drill`). Same plan as production `aidjobs-db`.

| Basis | Amount |
|---|---|
| List / credits note (`aws-credits-and-services.md`, verified 13 Dec 2026) | **~$15 / month** for Lightsail managed PostgreSQL Standard 1 GB |
| Hourly (calendar month ≈ 730 h) | **~$0.021 / hour** |
| Same-day drill (delete same day; e.g. 2–8 hours) | **~$0.04 – $0.17** (credits cover Lightsail) |
| High-availability variant | **Not used** for this drill (~$30/mo); keep Standard |

Do not leave the throwaway instance running overnight (~$0.50/day if left up).

---

## Exact create steps (from runbook Phase B)

Runbook currently gives an **outline**; full shell commands are written when create is approved. Steps in order:

1. **Owner says go** with the approval phrase above.
2. In Lightsail (**Singapore**), create a **new** managed PostgreSQL **17** database, **Standard 1 GB**, **private** mode, throwaway name (example: `aidjobs-restore-drill`). **Do not overwrite `aidjobs-db`.**
3. From the production server (or an SSH tunnel), `pg_restore` the weekly dump into a **new** database on that throwaway instance (use the verified dump above, or a newer one if taken first).
4. Time wall clock; check `jobs` / `sources` counts; confirm production still points at `aidjobs-db`.
5. Delete the throwaway Lightsail database **the same day**.
6. Record elapsed time, cost note, and deletion in ledger W-64 / T1-02.

**Alternative (no dump file):** Lightsail console → `aidjobs-db` → restore to a **new** database from point-in-time (restores the four personal tables too). Still requires owner go before creating anything.

### What not to do (runbook)

- Do not change the production backend `.env` to the scratch database.
- Do not crawl, backfill, or reindex against a restore drill.
- Do not leave a throwaway Lightsail database running overnight.
- Do not put the four personal tables into the weekly dump without a new owner decision.

---

## Exact delete / cleanup steps (from runbook Phase B)

1. After counts are recorded, **delete the throwaway Lightsail managed database** (the drill instance only — never `aidjobs-db`).
2. Confirm production still uses `aidjobs-db` (backend / PgBouncer unchanged).
3. Drop any scratch logical DB created only for the drill if it somehow remains on another instance (should not apply if the whole Lightsail DB instance is deleted).
4. Clear any temporary session passwords / tunnel state used for the restore (`PGPASSWORD` etc.).
5. Record deletion + elapsed time + cost note in W-64.

---

## Ready-to-create checklist

- [x] Runbook Phase B read (`docs/runbooks/restore-database.md`).
- [x] Local weekly dump exists and lists `jobs` + `sources`.
- [x] S3 copy exists for the same dump object in `aidjobs-db-backups`.
- [x] Scheduled backup + age-check tasks present (Interactive).
- [x] Cost estimate recorded (~$15/mo ≈ $0.021/h; delete same day).
- [x] Create and delete steps listed; production `aidjobs-db` must not be overwritten.
- [ ] **Owner reply with:** `Approve create throwaway Lightsail DB aidjobs-restore-drill (Phase B)`
- [ ] **STOP until that phrase** — then execution may create the throwaway DB and continue Phase B.

---

## Blockers

| Severity | Item |
|---|---|
| **Hard** | Owner create approval not yet given — **STOP**. |
| Soft | Newest dump is from 13 December (age OK under 8 days); optional fresh dump before restore if desired. |
| Soft | Runbook Phase B is outline-only; full `pg_restore` commands are produced after create approval. |

**No AWS database was created in this readiness step.**

---

## Phase B create attempt (same day)

Owner approved create with the exact phrase on 17 December 2026. **Create did not succeed** — Lightsail-capable credentials unavailable; console SPA blocked in automation. No throwaway DB left running; cost $0. Full record: `docs/architecture/t1-02-phase-b-result-2026-12-17.md`.
