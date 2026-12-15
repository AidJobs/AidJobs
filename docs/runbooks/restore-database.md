# Restore the AidJobs production database

Written for a fresh agent or another person. Follow the steps in order. Print nothing secret. Do not point production at a scratch database. Do not crawl, write production, or reindex unless the owner asks.

Ledger: W-64 (technical-debt plan T1-02). Related: `scripts/backup-aws-db.ps1`, `scripts/with-readonly-db.ps1`, `docs/architecture/supabase-to-aws-migration-plan.md`.

## What exists

| Layer | What it is | Keeps | Location |
|---|---|---|---|
| Lightsail automatic backups | Provider point-in-time restore (5-minute steps) to a **new** database | Whole database, including the four personal tables | Lightsail console → database `aidjobs-db` → Snapshots and restore |
| Weekly off-server dump | `pg_dump` custom format through an SSH tunnel as `aidjobs_readonly` | Public schema **except** `users`, `payments`, `find_earn_submissions`, `findearn_submissions` | This PC: `C:\Users\DELL\aidjobs-backups\weekly\aidjobs-aws-*.dump`; second copy in private S3 `aidjobs-db-backups` (Singapore; put-only IAM `aidjobs-backup-uploader`) |
| Pre-cutover dump | One-off from 13 December 2026 | Full dump taken before the Supabase → AWS cutover | Outside the repo: `C:\Users\DELL\Documents\AidJobs App\db-backups\` |

**Decision (owner, 15 December 2026):** keep those four personal tables out of the weekly dump. Recover them from Lightsail PITR if needed. When employer payments go live, plan a separate encrypted dump of only those tables.

## Secrets and keys (names only)

| Name | Where | Used for |
|---|---|---|
| `AIDJOBS_READONLY_DB_URL` | SecretStore vault `AidJobsLocal` | Weekly dump; must point at `127.0.0.1:15432` while the tunnel is up |
| `RESEND_API_KEY` | Same vault | Failure / stale-backup email from this PC |
| `AIDJOBS_BACKUP_ALERT_TO` | Same vault | Recipient (normally `mir@aidjobs.co`) |
| `AIDJOBS_BACKUP_ALERT_FROM` | Optional, same vault | From address; defaults to the crawl-health Resend From |
| SSH key | `C:\Users\DELL\aidjobs-backups\ssh\LightsailDefaultKey-ap-southeast-1.pem` | Tunnel through `ubuntu@47.131.100.91` |
| RDS CA bundle | `C:\Users\DELL\aidjobs-backups\rds-global-bundle.pem` | `verify-full` through the tunnel |
| `AIDJOBS_BACKUP_S3_BUCKET` | Same vault (`aidjobs-db-backups`) | Enables the post-dump S3 upload |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | Same vault (put-only user) | SigV4 upload via `scripts/backup-aws-db-upload-s3.ps1` |
| `AIDJOBS_BACKUP_S3_REGION` | Optional, same vault | Defaults to `ap-southeast-1` |

Never print a secret or an `.env` file. To check a name is set: `node scripts/env_check.mjs NAME` (process env / project `.env` only) or confirm the vault name exists without printing the value.

## Scheduled backup logon (owner decision, 15 December 2026)

**Tried:** Password logon ("run whether signed in or not"). On this PC the account is a Microsoft account (`mir.m@outlook.com`). Task Scheduler rejected the credential even when the Microsoft password was correct (known Windows + MSA limitation with PIN / Hello).

**Chosen:** Interactive logon + daily age-check email.

1. Re-register with `scripts/install-backup-scheduled-tasks.ps1` (default = Interactive; no Windows password prompt).
2. Registers **AidJobs weekly AWS database backup** (Sundays 10:00) and **AidJobs daily backup age check** (every day 10:30).
3. `StartWhenAvailable`: if the PC was off at the scheduled time, the task runs when Mir next signs in.
4. If the newest dump is missing or older than 8 days, the age check emails `AIDJOBS_BACKUP_ALERT_TO` (Resend). That is what stops a missed week from being silent.
5. Optional later: `-PasswordLogon` if a local Windows password account is created for backups.

After install, confirm:

```powershell
Get-ScheduledTask -TaskName 'AidJobs weekly AWS database backup','AidJobs daily backup age check' |
  Select-Object TaskName, State, @{n='Logon';e={$_.Principal.LogonType}}
```

`Logon` should be `Interactive`.

**After this branch merges:** re-run `install-backup-scheduled-tasks.ps1` from the main folder (`AidJobsGit`), not a worktree. The tasks currently point at the scripts path used at register time; deleting the worktree would break Sunday's run until they are re-registered.

## Phase A — restore into a disposable local database (no AWS resource)

Needs PostgreSQL 17 on this PC (`postgresql-x64-17` is the usual Windows service). Time the wall clock from create to verified counts.

**Important:** Lightsail/RDS dumps include `ALTER COLUMN ... SET (pg_attver=…)`. Vanilla PostgreSQL rejects that option, so a direct `pg_restore` into a local database creates no tables. Always strip those lines (the helper below does it).

**One command (preferred):**

```powershell
& .\scripts\restore-aws-db-local.ps1
```

That script: picks the newest weekly dump, converts to SQL, drops every `pg_attver` line, creates `aidjobs_restore_drill`, restores, prints `jobs` / `sources` counts and whether any of the four personal tables are present (must be 0), then drops the database unless `-KeepDb`.

**Hand steps (same idea):**

1. Pick the newest weekly dump and confirm it lists jobs and sources (`pg_restore --list`).
2. `pg_restore -f plain.sql dump` then delete every line matching `SET (pg_attver=`.
3. `createdb aidjobs_restore_drill` → `psql -f cleaned.sql` → count jobs and sources.
4. Drop the database; clear `PGPASSWORD` from the session.
5. Record elapsed time and counts in ledger W-64.

**Phase A result (15 December 2026):** dump `aidjobs-aws-20261213-195838.dump` (7,080,402 bytes) → cleaned restore → **4,616 jobs, 143 sources**, personal tables present **0**, wall clock **36 s** (plus a few seconds to build the cleaned SQL). Database dropped afterwards.

## Phase B — restore into a throwaway Lightsail database (creates a paid resource)

**Do not start until the owner says go.** Creating the database spends Lightsail credit (~$15/month until deleted; delete the same day).

Outline only (full commands when approved):

1. In Lightsail (Singapore), create a **new** managed PostgreSQL 17 database, Standard 1 GB, private mode, a throwaway name (for example `aidjobs-restore-drill`). Do **not** overwrite `aidjobs-db`.
2. From the production server (or a tunnel), `pg_restore` the weekly dump into a new database on that instance.
3. Time it; check jobs/sources counts; leave production pointing at `aidjobs-db`.
4. Delete the throwaway Lightsail database the same day.
5. Record elapsed time, costs note, and deletion in W-64.

Alternative provider path (no dump file): Lightsail console → `aidjobs-db` → restore to a **new** database from a point-in-time. That path restores the four personal tables too. Still ask before creating anything.

## What not to do

- Do not change the production backend `.env` to the scratch database.
- Do not run crawls, backfills, or reindex against a restore drill.
- Do not leave a throwaway Lightsail database running overnight.
- Do not put the four personal tables into the weekly dump without a new owner decision.
