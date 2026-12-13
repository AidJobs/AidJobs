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
