# AidJobs

A hiring and talent **platform** for the nonprofit and global development ecosystem (NGOs, charities, foundations, humanitarian and international development careers). A crawler reads organisations' career pages; the public site surfaces open opportunities.

**Start here:** `AGENTS.md`, then `docs/architecture/progress-ledger.md` (what is done, what is open, how the project is run). The rules are in `docs/architecture/aidjobs-migration-contract.md` and `docs/architecture/crawler-completion-plan.md`.

## Layout

```
apps/frontend/   Next.js 16 (App Router, TypeScript, Tailwind): the public site and the admin
apps/backend/    FastAPI (Python 3.11.9): the API, the crawler, and the scheduler
infra/           database schema (schema.sql), seed data, migrations, and the database roles (roles/)
docs/            architecture records and plans
scripts/         pre-deploy checks, the settings checker, and the scripts that read the secret vault
```

## Services

- Frontend: AWS Amplify Gen 3 (`aidjobs-frontend`, us-east-1, Amplify Pro), canonical `https://www.aidjobs.co`; apex `aidjobs.co` redirects 308 to www. Production tracks `main` and auto-deploys on push (restored 26 December 2026, #609); a spare app `aidjobs-frontend-2` tracks `main` with deploy-on-push off (since 26 December 2026) and serves no domain. The unused Vercel project is kept only as the fallback until the owner decides to remove it. Backend: AWS Lightsail (Singapore, behind Caddy at `api.aidjobs.co`; merging to `main` deploys it when backend paths change). Database: AWS Lightsail PostgreSQL 17 (private), reached through PgBouncer on the same server with verified TLS. Supabase was the database until 13 December 2026; that project is paused and kept aside. Render is no longer used (its service is suspended).
- Search runs on the database; there is no separate search engine.
- AI extraction (OpenRouter) is optional; crawls run without it.

## Local development

1. Copy `.env.sample` to `apps/backend/.env` and `apps/frontend/.env.local` and fill in the values. It lists names only. The database setting points at the local database below, never at production.
2. `npm install`, then the backend's Python packages:
   - On Linux with Python 3.11.9, as the Lightsail server and CI do: in a fresh virtual environment (the script upgrades `pip` and `setuptools` in whichever `python` is on the path), from `apps/backend`, `bash scripts/render_build.sh`, then, for the tests, `python -m pip install --require-hashes --build-constraint build-tools.txt -r requirements-test.txt`.
   - On Windows, with Python 3.11 in a virtual environment: `pip install -r apps/backend/requirements-test.in`, the direct pins without the lock. The lock files are for Linux and Python 3.11.9 only (some locked packages, such as `uvloop`, do not install on Windows), and several pins do not install on Python 3.14, so CI is the faithful test.
3. `npm run dev` starts the frontend on port 5000 and the backend on port 8000.

Other scripts: `npm run lint`, `npm run test`, `npm run build`, `npm run pre-deploy`.

## Local database

Local work and tests use PostgreSQL 17 on this machine (security plan, stage 6). Production is reached only through the read-only login, and only for checks.

1. Install PostgreSQL 17 with the official Windows installer (postgresql.org, "Download", Windows), as a service on port 5432. The password it asks for belongs to the local `postgres` user only. Its tools are in `C:\Program Files\PostgreSQL\17\bin`.
2. Create the databases: `createdb -U postgres aidjobs_dev` and `createdb -U postgres aidjobs_test`.
3. Apply the committed production-shaped baseline (T1-04 / W-67): `psql -U postgres -d aidjobs_dev -v ON_ERROR_STOP=1 -f infra/schema_baseline.sql`. To refresh that file from live (ask the owner first): `& .\scripts\dump-schema-baseline.ps1`. Weekly drift: `& .\scripts\check-schema-drift.ps1`. Migrations: `python apps/backend/scripts/migrate.py check` (T1-05); Gate 8 stays under `infra/migrations/held/` until an explicit apply approval (W-69 / D-7 columns applied 16 December 2026 under W-72).
4. Point `AIDJOBS_DB_URL` in `apps/backend/.env` at `aidjobs_dev` on `localhost`. (Since 13 December 2026 the variable is called `AIDJOBS_DB_URL`; it was `SUPABASE_DB_URL` while the database was Supabase. The old name is no longer read anywhere. To rename the line in your own `.env` without showing it: `(Get-Content apps\backend\.env) -replace '^SUPABASE_DB_URL=','AIDJOBS_DB_URL=' | Set-Content apps\backend\.env`.)
5. Tests: from `apps/backend`, the CI lists (progress ledger, operating conventions). The crawl-ownership tests need `TEST_DATABASE_URL` set to `aidjobs_test` on `localhost` in that shell, and `AIDJOBS_DB_URL` not set there.

## Secrets on this machine

Production secrets live in the backend's `.env` on the Lightsail server and in Amplify (the frontend's). The unused Vercel project is kept only as the fallback. Two stay on this machine, in Microsoft's free SecretStore vault for PowerShell, read by scripts only while a command runs: the read-only database login (`AIDJOBS_READONLY_DB_URL`) and the Vercel preview bypass key (`VERCEL_AUTOMATION_BYPASS_SECRET`). The vault also keeps the local database's `postgres` password (`AIDJOBS_LOCAL_PG_SUPERUSER_PASSWORD`, local only), the employer demo's OpenRouter key (`AIDJOBS_OPENROUTER_API_KEY`, W-51), and (W-64) backup-alert names `RESEND_API_KEY`, `AIDJOBS_BACKUP_ALERT_TO` (optional `AIDJOBS_BACKUP_ALERT_FROM`), and S3 second-copy names `AIDJOBS_BACKUP_S3_BUCKET`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` (optional `AIDJOBS_BACKUP_S3_REGION`, default `ap-southeast-1`). No env file holds a production secret, and production's database master password is kept nowhere (security plan, stage 6, done 13 November 2026): if it is ever needed, for a restore for example, reset it (since 13 December 2026: in the Lightsail console, database `aidjobs-db`, Connect; before that, in Supabase).

Once, in PowerShell:

```powershell
Install-Module Microsoft.PowerShell.SecretManagement, Microsoft.PowerShell.SecretStore -Scope CurrentUser
Register-SecretVault -Name AidJobsLocal -ModuleName Microsoft.PowerShell.SecretStore -DefaultVault
Set-SecretStoreConfiguration -Scope CurrentUser -Authentication None -Interaction None -Confirm:$false
```

With `-Authentication None` the vault is encrypted for your Windows account and opens without a password, so scripts and the agent's checks can read it; anyone signed in as you can too, which is why only the read-only login and the preview key go there.

- The read-only login (`AIDJOBS_READONLY_DB_URL`) was stored at the AWS cutover (13 December 2026); the next points show how it reaches the database. To change its password, make the statement with `apps/backend/scripts/db_role_password.py` (it never prints the password), run it on the database as the master user, then replace the vault entry with `Set-Secret`.
- The preview key: `Set-Secret -Name VERCEL_AUTOMATION_BYPASS_SECRET` (it asks for the value without showing it), then remove it from your environment: `[Environment]::SetEnvironmentVariable('VERCEL_AUTOMATION_BYPASS_SECRET', $null, 'User')`.
- To use them, from a PowerShell prompt: `& .\scripts\with-readonly-db.ps1 -- <command>` and `& .\scripts\with-secret.ps1 -Name VERCEL_AUTOMATION_BYPASS_SECRET -- <command>`. The read-only check: `& .\scripts\with-readonly-db.ps1 -- apps\backend\.venv311\Scripts\python.exe apps\backend\scripts\db_readonly_check.py`.
- To move a stored value into a dashboard (for example the application login into the server's `.env` or an Amplify setting), never displaying it: `& .\scripts\copy-secret-to-clipboard.ps1 AIDJOBS_APP_DB_URL`. It refuses while Windows' clipboard history (Win+V) or cloud clipboard is on, waits for Enter after you paste, then clears the clipboard.
- To see what is stored, by name only: `Get-SecretInfo | Select-Object Name`.
- **Since 13 December 2026 the production database is on AWS Lightsail (PostgreSQL 17.12, private: only the Lightsail server can reach it).** The vault's `AIDJOBS_READONLY_DB_URL` is now the AWS read-only login, written with the host `127.0.0.1:15432`, which is a local end of an SSH tunnel through the server (`ssh -N -L 15432:<database endpoint>:5432 -i <Lightsail key> ubuntu@47.131.100.91`). The old Supabase read-only login is kept, unused, as `AIDJOBS_SUPABASE_PAUSED_READONLY_DB_URL` until Supabase is deleted. The AWS master password is not stored anywhere: it is shown in the Lightsail console (database, Connect) or can be changed there. The application login's password lives only in the server's `apps/backend/.env`.
- The weekly backup runs by itself: the Windows scheduled task "AidJobs weekly AWS database backup" (Sundays 10:00; if the PC is off it runs when it is next on) calls `scripts/backup-aws-db.ps1`. A second task, "AidJobs daily backup age check" (daily 10:30), emails if the newest dump is missing or older than 8 days. Both use **Interactive** logon by default (MSA/PIN blocked Password logon; a daily age-check email covers a missed Sunday): register with `& .\scripts\install-backup-scheduled-tasks.ps1` (see `docs/runbooks/restore-database.md`). The backup script opens the tunnel, runs `pg_dump` through the read-only login without the four personal-data tables, checks the file with `pg_restore --list`, keeps the newest 8 in `C:\Users\DELL\aidjobs-backups\weekly\`, emails on FAIL (Resend), uploads a second copy to private S3 bucket `aidjobs-db-backups` when the vault holds the S3 names (`scripts/backup-aws-db-upload-s3.ps1`), writes `backup.log` there, and closes the tunnel. The SSH key lives under `C:\Users\DELL\aidjobs-backups\ssh\` (move with `scripts/move-backup-ssh-key.ps1`). Run by hand, before each database change as well (ledger, W-43): `& .\scripts\backup-aws-db.ps1`. The server's own database also keeps 7 days of automatic backups with point-in-time restore (to a new database).
- To run any other command as the read-only login while the tunnel is open, for example `pg_dump` by hand, start the tunnel in another window, then `& .\scripts\with-readonly-db.ps1 -Libpq -- <command>`; the dump command is the one in `scripts/backup-aws-db.ps1`.

## Backend dependencies

`apps/backend/requirements.in` lists the direct dependencies; `requirements.txt` is the full lock the server installs, every package at an exact version with its hashes. `requirements-test.in`, `build-tools.in`, `lock-tools.in`, and `audit-tools.in` are locked the same way. To add or change a package: edit the `.in` file, run `bash scripts/lock.sh` from `apps/backend` with uv 0.13.6 on the path (`python -m pip install --require-hashes -r lock-tools.txt`), and commit the `.in` and `.txt` files together. A version published after the cut-off date in `lock.sh` needs the date moved first, in its own pull request: moving it re-resolves every package, and the diff shows each move. CI fails when the lock files differ from what the script produces, and rehearses the server's build (`scripts/render_build.sh`, the name is historical; the Lightsail deploy runs it too) in a fresh environment.
