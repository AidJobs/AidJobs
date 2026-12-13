# Moving the database from Supabase to AWS (Lightsail): plan

Written 13 December 2026. **Status: proposed; not approved.** The user decided on 13 December 2026 that the first thing to do is move from Supabase to AWS, starting immediately, with every doubt resolved first and everything recorded. This plan is the result of that check. It needs the user's approval before anything is created (see section 9). Evidence, prices and credit coverage are in `aws-credits-and-services.md` (sections 1 to 10); this file does not repeat them.

This is a production database change under `aidjobs-migration-contract.md`: it needs this plan, an independent review of it, and the user's recorded decision (section 9).

## 1. What moves and where it goes

| | Now | After |
| --- | --- | --- |
| Database | Supabase Free, PostgreSQL 17, 52 MB, through the pooler as `aidjobs_app` | **Lightsail managed PostgreSQL 17.12, Standard 1 GB ($15 a month, 40 GB SSD), Singapore, private mode**, database `aidjobs` |
| Backend host | Lightsail 2 GB server, Caddy, `api.aidjobs.co` | unchanged (the new database is reachable from it privately) |
| Frontend, DNS, email | Vercel, Spaceship, Resend | unchanged |
| Backups | none automatic (own `pg_dump`) | 7 days automatic with point-in-time restore (5-minute steps), plus the weekly `pg_dump` kept |
| Cost | Supabase $0 (over quota) | $15 a month from the Activate credit; about $27 a month with the server; runway to 31 October 2028 with about $526 to spare |

Only the database moves. Auth, Storage, Realtime and Edge Functions are not used, so nothing else has to be replaced.

## 2. Why this and not the alternatives

- **Egress, the reason for leaving Supabase:** the 1 GB plan includes 100 GB a month, and the server-to-database traffic over private addresses in the same Region is free and not counted at all. The 13 GB a month that exceeded Supabase's 5 GB would cost nothing here (`aws-credits-and-services.md` section 9).

- **Lightsail managed database, not RDS:** the same console, Region and private network as the server, no VPC peering, 7-day backups included, $15 against about $21 for the smallest RDS. RDS stays the upgrade path if Lightsail's limits ever bind (Lightsail offers a snapshot-to-larger-plan route first).
- **Private mode only:** public mode has no IP allow-list. Local checks and backups use an SSH tunnel through the server.
- **1 GB plan:** the database is 52 MB; launch size (thousands of jobs) is a few hundred MB. A larger plan is one snapshot restore away.
- **PostgreSQL 17.12:** same major version as Supabase, so the dump restores without version differences and the installed `pg_dump` 17.11 works.
- **No code change:** the backend reads one URL from the host `.env`. The cutover changes its value. No deployment, so no merge to `main` is needed for the move itself.

## 3. Steps

Nothing in steps 1 to 4 touches the live site or the Supabase data.

### Step 1: create the database (needs approval, section 9)

In the Lightsail console, Singapore: create database, PostgreSQL 17.12, Standard 1 GB, name `aidjobs-db`, master database `aidjobs`, **private mode**, automatic backups on (default). Cost begins at once ($0.02 an hour, covered by the credit). If the account refuses because it has no payment history, stop and report.

### Step 2: hand over the master password (user, about one minute)

The Lightsail master password is shown only in the console. The agent will give the user one command to run on the host over SSH that asks for the password without echoing it and writes the connection string to a mode-600 file outside the repository. The agent then uses that file without printing it. No secret appears in chat, logs or the repository.

### Step 3: rehearsal on a scratch database `aidjobs_rehearsal`

1. Check the four personal-data tables hold nothing: in the Supabase SQL editor the user runs `select (select count(*) from users), (select count(*) from payments), (select count(*) from find_earn_submissions), (select count(*) from findearn_submissions);` and tells the agent the four numbers. If all are zero, those tables are created empty from `infra/supabase.sql`. If any is not zero, use the `postgres` login for the dump instead (the user resets its password in the dashboard and stores it in the vault; this plan is paused until then).
2. Dump the other tables through `scripts/with-readonly-db.ps1 -Libpq` with `pg_dump` 17 (`--no-owner --no-privileges`, custom format). Copy the file to the host over SSH.
3. On the host, restore into `aidjobs_rehearsal`. Prove, one by one: the three extensions (`uuid-ossp`, `pgcrypto`, `pg_trgm`) create; the `jobs_tsv_update` trigger and `search_tsv` column and every index exist; row counts match Supabase table by table.
4. Create the roles from `infra/roles/01_create_roles.sql` and `02_grants.sql` (adapted: they were written for the Supabase SQL editor; the `anon`, `authenticated` and `service_role` roles are created first, as `infra/supabase.sql` does). Passwords are set with SCRAM verifiers as in `scripts/set-db-role-password.ps1`; nothing is printed.
5. **Row-Level Security:** try `ALTER ROLE aidjobs_app BYPASSRLS` as the master user. If refused, disable RLS on the tables of the new database (no Data API exists on it). Record which route worked.
6. Run the backend test suite against the rehearsal database, including `tests/test_db_roles.py`.
7. Start a second backend on the host, port 8001, `AIDJOBS_DISABLE_SCHEDULER=true`, pointing at the rehearsal database. Compare with the live backend: `/api/db/status`, open-job count, facet counts, a set of fixed searches (same results and order), and one job detail. Then a short load check (about 50 parallel requests) to see the 1 GB plan's `max_connections` is not hit. Stop the second backend.
8. Time the whole restore (expected: minutes) and write the exact commands into the ledger so the cutover is a rerun.

### Step 4: independent review

A review by a separate agent of this plan, the rehearsal evidence and the cutover commands, as the approval rules require. Fixes are part of this step.

### Step 5: cutover (separate "go" from the user, with the time named; about 10 minutes)

1. Add `PGSSLMODE=require` to the host `.env`.
2. Stop the backend service (`systemctl stop aidjobs-backend`). The site's data calls fail for the next few minutes; the frontend stays up.
3. Dump the live data again (read-only login), restore into the real database `aidjobs`, apply roles and the RLS result from step 3, check row counts.
4. Change the value of `SUPABASE_DB_URL` in the host `.env` to the new private URL (user `aidjobs_app`, no pooler suffix), keeping the old value in a mode-600 file beside it for rollback.
5. Start the service. Check `/api/healthz`, `/api/db/status`, the open-job count, a search, a job page on aidjobs.co, and the admin pages through the read-only guard. Let one scheduled crawl run and check it wrote to the new database.

**Rollback** (about 2 minutes): put the old `SUPABASE_DB_URL` back and restart. Supabase is not touched, so it holds everything up to the cutover; only crawl data written after it would be lost, and the crawler refills it. Supabase stays in place for one to two weeks, then the user decides to delete the project (a separate, later approval).

### Step 6: after the move (same session, small)

- Record in the ledger: the commands, the RLS route, the measured times, the date, the new variable value's shape (never the value).
- `scripts/with-readonly-db.ps1` and the weekly backup keep working unchanged through an SSH tunnel; add the tunnel command to `README.md`. Add a weekly dump copied off the server (S3 bucket, or the local archive as now).
- CloudWatch alarm on database CPU and storage, and the existing AWS Budgets alert. Check the January invoice to confirm the credit pays the database line and GST applies only to the remainder (ledger item).
- Update `supabase-egress-plan.md`: the egress problem ends with the move. Optional later tidy-up: rename `SUPABASE_DB_URL` to a generic name, as a normal small step with tests.

## 3A. Result of steps 1 to 3 (13 December 2026, IST afternoon)

Approved by the user at about 14:00 IST; done by about 15:00. Nothing on the live site or in Supabase was changed.

| Item | Result |
| --- | --- |
| Step 1 | Created `aidjobs-db`: Lightsail managed PostgreSQL 17.12, 1 GB, Singapore Zone A, private mode, automatic backups on. The account **can** create a database without a payment method. Master login `dbmasteruser`, default database `dbmaster`; endpoint `ls-54cbf1d3608c2ae5829190f181501f1dae569057.clegusigcxl7.ap-southeast-1.rds.amazonaws.com` (not a secret; reachable only from the server). Cost $15 a month from the credit. |
| Step 2 (secrets) | The user typed the master password and pasted the read-only URL on hidden prompts in their own terminal. Both are kept, mode 600, in `~/.aws-db-copy-secrets` on the server so a rerun needs no typing. **Delete after the move: `shred -u ~/.aws-db-copy-secrets`.** The new logins' passwords were generated on the server into `~/.aidjobs-aws-<database>.env` (mode 600). Nothing secret reached the chat or the repository. |
| Server changes | The PostgreSQL project's package repository and `postgresql-client-17` (17.12) were added to the server; no service restarted. The user's key file's inherited permission for the group `CodexSandboxUsers` was removed (user-approved) so OpenSSH would accept it. |
| Rehearsal copy | Script `infra/aws/aws-db-copy.sh` (branch `aws-db-rehearsal`): dump 7.3 MB, restore in one transaction into `aidjobs_rehearsal`. **35 of 35 tables matched Supabase row for row** (4,616 jobs, 143 sources, 1,319 crawl logs, 1,190 extraction logs, and so on), no differences. |
| RLS | The Lightsail master user **may grant `BYPASSRLS`**: both logins were created with it, as on Supabase. As `aidjobs_app`, `select count(*) from jobs` returns 4,616. The fallback (disable RLS) is not needed. `infra/roles/03_verify.sql` output matches the intended grants exactly (the application login has the planned privileges on 26 tables, the read-only login SELECT on 35, neither any on `users`, `payments` and `find_earn_submissions`). |
| Fixes the rehearsal found | (1) the Supabase URL's query part is not accepted by `psql`, so the script splits it into host, port, user and password; (2) the dump creates the `public` schema, so the empty one is dropped first; (3) 10 policies call Supabase's `auth.role()`, so a stand-in `auth` schema with `role()`, `uid()`, `jwt()` is created before the restore (inert on this private database). These are in the script. |
| Extensions | `uuid-ossp 1.1`, `pgcrypto 1.3`, `pg_trgm 1.6`, in schema `extensions`; database search path `"$user", public, extensions` as on Supabase. `extensions.uuid_generate_v4()` and `similarity()` work as `aidjobs_app`. |
| Personal-data tables | `users`, `payments`, `find_earn_submissions` created empty from `infra/supabase.sql`; `findearn_submissions` (not used by any code) is not created. **The four Supabase counts are still to be confirmed before the real cutover** (step 3.1). |
| Live comparison | A second backend (port 8001, scheduler off, Meilisearch variables unset, pointing at `aidjobs_rehearsal`) was compared with the live backend. 9 of 10 search queries gave the same total and the same first 20 ids; the facets and three job detail pages were identical. The tenth (the empty query) differs only in the first item: the row "Pitch a Role / General Opportunities" changed on the live database after the copy (its row hash differs), which moves it in the default order. The final comparison at cutover, with the crawler stopped, will be exact. The second backend was stopped afterwards. |
| Load check | The app's own rate limiter returns HTTP 429 for about 80 of 200 requests from one address, so a 50-parallel test through the app cannot measure the database. The database's `max_connections` is **81**; the application login is limited to 15 connections, as on Supabase, so the limit is not close. |
| Backups | Automatic backups on; point-in-time restore available. First `pg_dump` taken as a part of the copy only; the weekly dump routine is step 6. |

**The four Supabase counts (read by the agent in the SQL editor, 13 December 2026, about 14:50 IST): `users` 0, `payments` 0, `find_earn_submissions` 2, `findearn_submissions` 0.** The two `find_earn_submissions` rows are pending "Find & Earn" submissions of 4 November 2025 (`unicef.org`, `who.int`; no notes; one 9-character submitter that is not an email), apparently tests. **Decision of the user, 13 December 2026: leave them in Supabase; the feature is not needed now** (it may return later). The new database gets the table empty. Nothing else is left behind.

The cutover is scripted in `infra/aws/aws-cutover.sh` (run on the server by the agent over SSH with the user's go): it records fixed searches, backs up `.env` (mode 600), stops the backend, runs the final copy (must end `RESULT: OK`, so every table matches), clears crawl locks, replaces the `SUPABASE_DB_URL` line and adds `PGSSLMODE=require` plus a temporary `AIDJOBS_DISABLE_SCHEDULER=true` (the `.env` is never printed, only counted; the secret guard forbids reading it), starts the backend, checks `/api/healthz`, `/api/db/status` and that the fixed searches are identical to before, then removes the scheduler switch and restarts. **Any failure after the backup restores the old `.env` and restarts the backend on Supabase.**

### 3B. Independent review (step 4, 13 December 2026) and its fixes

An independent reviewer read the plan, both scripts, the role scripts and the contract. It found three blockers and several smaller issues. All are fixed in the scripts (checked with `bash -n`; not yet run end to end):

- **Rollback restarted nothing** (it used `start` on a running process, which keeps the old environment). Now `restart`, then it confirms `.env` is byte-identical to the backup.
- **The before-snapshot was taken while the crawler could still write.** Now the cutover first turns the scheduler off and restarts, then records the searches, then stops and copies.
- **The "1 to 2 weeks of rollback" is not real after 15 December** (Supabase returns HTTP 402 while the organisation is over quota; the user chose no Pro bridge on 13 December). So: URL rollback is valid only while Supabase still answers. The cutover keeps a mode-600 dump of the final Supabase data (`~/aidjobs-pre-cutover-<time>.dump`); copy it off the server after the cutover. Lightsail's 7-day point-in-time restore (to a new database) covers the time after.
- Smaller fixes: the copy exits 1 unless every table matches and the write test passes; the cutover uses only that exit code; passwords no longer appear on any command line; the `.env` backup is checked; a second cutover run is refused unless `CUTOVER_RERUN=yes` (it would drop the crawls written since); the `BYPASSRLS` fallback runs only for a real refusal; a write as `aidjobs_app` through the search trigger (rolled back) and a job page check are part of the acceptance; the scheduler goes back on only after all checks pass.
- Still to do on the day of the cutover: put the two scripts on the server from the head commit and compare their checksums; do not merge to `main` during the window (a deploy restarts the service); confirm `.deploy-env` does not set `SUPABASE_DB_URL`; weekly off-server dump and the CloudWatch alarm the same day; keep `~/.aws-db-copy-secrets` and `~/.aidjobs-aws-aidjobs.env` until the passwords are in the vault.

### 3C. Cutover done, and the end-to-end finish (13 December 2026)

- **Cutover (about 15:25 IST):** done as in section 3B; 35 of 35 tables identical, write test and job page passed, 7 fixed searches identical, about 3 minutes of downtime, crawler writing to the new database afterwards. The user's decision the same day: Supabase is paused and kept aside, not deleted and not relied on for the website.
- **Vault:** the AWS read-only login is the vault's `AIDJOBS_READONLY_DB_URL` (host `127.0.0.1:15432`, the local end of an SSH tunnel); the old Supabase one is kept as `AIDJOBS_SUPABASE_PAUSED_READONLY_DB_URL`. By the stage 6 rule (only the read-only login on this machine) the master password and the application password were **not** put in the vault: the master password is always shown in the Lightsail console (and can be changed there); the application password lives only in the server's `.env`. Because the master password was displayed once in this chat's browser view, **change it in the Lightsail console (database, Connect, Change password) and do not store it** (nothing uses it now).
- **Weekly backup (off the server, to this PC):** `scripts/backup-aws-db.ps1`, run by the Windows scheduled task "AidJobs weekly AWS database backup", Sundays 10:00. First manual run 13 December 2026 15:43 IST: 7.2 MB, `pg_restore --list` shows jobs and sources. Keeps 8 dumps in `C:\Users\DELL\aidjobs-backups\weekly\`. Plus Lightsail's automatic 7-day backups with point-in-time restore (to a new database), and the final pre-cutover dump (`C:\Users\DELL\Documents\AidJobs App\db-backups\`).
- **Alarms (Lightsail database metrics; email to `mir@aidjobs.co`):** CPU at or above 80% for 3 times in 20 minutes; free storage below 10 GB; database connections at or above 50 twice in 20 minutes (the cap is 81). **The email address must be verified once** (a message from no-reply@sns.amazonaws.com sent 13 December 2026; valid 24 hours; "Resend verification" in Lightsail, Manage contacts, if it lapses). Until then no email arrives, though the console shows the banners.
- **Cost:** the database is the $15 a month plan from credits; Lightsail alarms and email notifications have no charge (Lightsail documentation; not re-fetched); the weekly dump moves about 7 MB a week through the server's included transfer (no charge); no S3 bucket was needed. All of it is inside the credits; the first proof is the January invoice.
- **Server clean-up done 13 December 2026:** `aidjobs_rehearsal` database dropped; `~/.aws-db-copy-secrets` and `~/.aidjobs-aws-aidjobs.env` shredded; `aws-cutover.sh` and `aws-db-copy.sh` removed from the server (they stay in the repository; a second cutover run would drop the live database). Kept for the rollback window: `~/env-backup-before-aws-20261213T095247Z` and `~/aidjobs-pre-cutover-20261213T095247Z.dump`; delete both on or after 20 December 2026 (a week without trouble).
- **Supabase paused (13 December 2026, about 17:10 IST, by the agent at the user's explicit word "pause supabase"):** checked first, the project was running; after "Pause project" the dashboard shows it paused, "All data, including backups and storage objects, remains safe", **resumable from the dashboard until 17 January 2028**, and the data stays downloadable after that. Nothing was deleted. The site was checked healthy afterwards (`api.aidjobs.co` health ok, search 200, `git_sha` `ec3cd515`). Deleting the project is a separate approval. (An earlier line in this file said 90 days; that was a guess, the dashboard says until 17 January 2028.)
- **S3:** no S3 bucket exists in the account (S3 console, all regions, "General purpose buckets (0)", checked 13 December 2026); none was created for this move.
- **Alarm email:** the user confirmed the Lightsail alarm email subscription (the SNS "subscription confirmation" message for `Lightsail-Email-Topic-71248-446113083247`) on 13 December 2026. A test alarm was not triggered.
- **Merged:** [PR #512](https://github.com/AidJobs/AidJobs/pull/512), squash-merged as `ec3cd515` at the approved head `7f45e867` (CI green: backend, frontend, secrets); the branch was deleted on GitHub and locally; the main folder is on `main` at `ec3cd515`.

## 4. The date problem and the fallback

Supabase's dashboard (read 13 December 2026) says the project will be restricted from **15 December 2026**, which would return HTTP 402 to the backend. The ledger said 9 January 2027; the dashboard is the later reading. The moves above can finish by the evening of **14 December 2026 (IST)** if approvals come quickly. **Recommendation:** if the cutover is not complete by the morning of 15 December, upgrade the Supabase project to Pro ($25 a month, prorated; cancel after the cutover) so the site is never down. This is the user's decision; it is not taken yet.

## 5. Risks and how the plan covers them

| Risk | Cover |
| --- | --- |
| Account cannot create a database | Step 1 is the first action and costs nothing if refused; fallback RDS (section 2) or Pro bridge |
| `aidjobs_app` sees no rows (RLS) | Step 3.5 tests it before cutover; second route (disable RLS) is ready |
| Missing extension or index, search differs | Step 3.3 and 3.7 compare counts and fixed searches |
| 1 GB plan runs out of connections | Step 3.7 load check; larger plan is a snapshot away |
| Data written during the move | Backend stopped between the final dump and the switch (step 5.2 to 5.5) |
| Credit does not pay as expected | $15 a month is small; January invoice check; the bill is the only exposure |
| Secret exposure | Handover by prompt on the host only (step 2); no value in chat, logs or git |
| Database single point of failure | 7-day backups and point-in-time restore; high-availability plan costs double and is not needed now |

## 6. What this plan does not do

It does not delete Supabase, does not change application code or the schema, does not crawl, does not reindex search, and does not touch the Vercel, DNS or email setup.

## 7. Time

Steps 1 to 3 about three hours of work, step 4 about one hour, step 5 about 30 minutes including checks.

## 8. What the user does

1. Approve (section 9).
2. Run the one password command (step 2).
3. Run the four-count query in the Supabase SQL editor (step 3.1).
4. Name the cutover time and say "go" (step 5).
5. Decide the Pro bridge (section 4).

## 9. Approvals

| Approval | Covers | Status |
| --- | --- | --- |
| Decision to move to AWS | Direction | Given 13 December 2026 (user message) |
| This plan | Steps 1 to 4: create the database ($15 a month, credit-covered), the rehearsal, the review and its fixes | **Waiting** |
| Cutover go | Step 5 and step 6, at a named time | Waiting for the rehearsal result |
| Documentation merge | The documents written in this work, through a branch and pull request; the merge names its head commit | Waiting |
| Pro bridge | Upgrading Supabase only if the cutover has not finished by 15 December morning | Waiting |
