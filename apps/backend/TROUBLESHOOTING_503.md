# Troubleshooting HTTP 503 - Backend Not Responding

> **Rewritten 14 December 2026.** The backend runs on an AWS Lightsail server at
> `https://api.aidjobs.co` (systemd service `aidjobs-backend`, uvicorn on `127.0.0.1:8000`, behind
> Caddy). The database is AWS Lightsail PostgreSQL, reached through PgBouncer on the same server
> (`127.0.0.1:6432`). Render is suspended and Supabase is paused; neither is used. Details are in
> `README.md` and `docs/architecture/progress-ledger.md`.

## What HTTP 503 means

The backend is not running, not reachable, or cannot reach its database.

## Quick diagnosis

1. **Is the API up?** `curl https://api.aidjobs.co/api/healthz` (does not touch the database).
2. **Is the database reachable?** `curl https://api.aidjobs.co/api/db/status` should return
   `{"ok":true}`. UptimeRobot checks both every 5 minutes and emails the owners.
3. **On the server** (`ssh ubuntu@47.131.100.91` with the Lightsail key):
   - `sudo systemctl status aidjobs-backend pgbouncer caddy`
   - `sudo journalctl -u aidjobs-backend -n 100 --no-pager`
   - `sudo tail -n 50 /var/log/postgresql/pgbouncer.log`

## Common causes

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `healthz` fails, Caddy up | backend service stopped or crashed on start | read the journal, fix, `sudo systemctl restart aidjobs-backend` |
| `healthz` ok, `db/status` fails | PgBouncer down, database down, or a changed password | `sudo systemctl status pgbouncer`; check the Lightsail console (database `aidjobs-db`) |
| Journal: `could not verify certificate` | `PGSSLROOTCERT` file missing or the host name changed | the CA bundle is `/home/ubuntu/aws-rds-global-bundle.pem`; see the ledger entry on verified TLS |
| Journal: `AIDJOBS_DB_URL not set` | `.env` edited wrongly | `apps/backend/.env` names are in `.env.sample`; restore from the newest `~/env-backup-before-*` |
| Frontend shows 503, API is up | wrong `NEXT_PUBLIC_API_URL` in Vercel | it must be `https://api.aidjobs.co`; redeploy the frontend after changing it |

## Rollbacks recorded on the server

- Back to a direct database connection (without PgBouncer): `bash infra/pgbouncer/rollback-pgbouncer.sh`
  (restores the first `env-backup-before-pgbouncer-*`).
- Never print the contents of `.env`. To check a setting: `node scripts/env_check.mjs NAME`.

## Deploys

Merging to `main` deploys the backend automatically (GitHub Action "Deploy Lightsail": pull, rebuild,
restart, health check) and the frontend on Vercel. A manual run is under Actions, Deploy Lightsail.
