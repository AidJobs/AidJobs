# Rebuild an AidJobs backend server from the repository

Written for a fresh agent or another person. Follow the steps in order. Print nothing secret. **Ask before any cloud or Lightsail resource.** Do not crawl, reindex, mass-close, or apply EIN unless the owner asks. Host leftover deletes (T8-08 / 20 Dec window) are **not** part of this runbook.

**Plan:** `docs/architecture/t1-03-server-rebuild-plan.md`  
**Scripts:** `infra/lightsail/README.md`, `bootstrap-from-repo.sh`, `decrypt-env.sh`  
**Related:** `docs/runbooks/restore-database.md` (database), D-11 snapshots in `docs/architecture/debt-register.md`

---

## When to use what

| Situation | Prefer | Why |
| --- | --- | --- |
| This machine’s disk is intact; need last-known host state (TLS material, `/var/lib/aidjobs`, local `.env`) | **Restore from Lightsail snapshot** (D-11 automatic snapshots, keep **7**) | Recovers *this* disk; does not prove rebuild-from-git |
| Instance lost or you must prove the fleet can be rebuilt from git | **Bootstrap from repository** (`bootstrap-from-repo.sh`) | Success criterion: throwaway serves `/api/healthz` with the right commit |
| Database contents wrong/lost | `restore-database.md` (PITR / weekly dump) — separate from server bootstrap | DB ≠ app host |

T1-03 does **not** re-decide D-11. Confirm snapshots still On / keep 7 in the monthly checklist; do not change retention via API without an owner decision.

---

## Hard gates (every time)

1. **Ask before any resource** — throwaway instance, static IP, snapshot restore into a *new* machine, throwaway Postgres, extra disk.
2. No production DNS move for `api.aidjobs.co` during a drill.
3. Throwaway `.env` uses throwaway DB credentials (or a stub) and `AIDJOBS_DISABLE_SCHEDULER=true`.
4. Never `cat` / `printenv` secrets; use `node scripts/env_check.mjs NAME`.
5. Do not merge T1-01 deploy/rollback changes under this runbook.
6. Production host deletes are a separate owner approval.

### Suggested owner phrases

- Create throwaway instance:  
  `Approve create throwaway Lightsail instance for T1-03 prove (name aidjobs-rebuild-drill, Singapore, smallest Ubuntu, delete same day)`
- Create throwaway DB (if needed): separate phrase naming the DB (T1-02 style).
- Merge of any PR: named head SHA (ledger rule).

---

## Age decrypt (settings)

Production ciphertext stays **off git**. On the new host:

```bash
bash infra/lightsail/decrypt-env.sh \
  --identity ~/aidjobs-age-identity.txt \
  --ciphertext ~/env.age \
  --output ~/AidJobs/apps/backend/.env \
  --check AIDJOBS_DB_URL ADMIN_PASSWORD COOKIE_SECRET AIDJOBS_DISABLE_SCHEDULER AIDJOBS_MIGRATE_DB_URL
```

Placeholder names: `infra/lightsail/env.template` and root `.env.sample`.

---

## Throwaway prove checklist (after owner create-approval)

Do **not** start this list until the owner has approved the named throwaway resource(s).

1. Create instance + Lightsail Networking **22 / 80 / 443** (deny public `:8000`).
2. Clone private repo to `~/AidJobs`; checkout the `main` SHA under test.
3. Install throwaway `.env` (age or filled template): throwaway DB only; scheduler disabled.
4. Run:
   ```bash
   export AIDJOBS_BOOTSTRAP_ROLE=throwaway
   export AIDJOBS_EXPECTED_SHA='<full-or-short-sha>'
   bash infra/lightsail/bootstrap-from-repo.sh --prove --with-deploy
   ```
5. Assert `GET http://127.0.0.1:8000/api/healthz` → `status: ok` and `git_sha` matches. `aidjobs-crawler` is installed and stays off on a throwaway host. Bootstrap refuses a throwaway host unless `.env` has `AIDJOBS_DISABLE_SCHEDULER=true`.
6. **Same-day delete** of throwaway instance (and any throwaway DB). Record a short result note (like T1-02 Phase B).
7. Confirm production `aidjobs-backend` untouched; D-11 keep 7 unchanged.

Optional PgBouncer on throwaway: `--with-pgbouncer` and set `AIDJOBS_PGBOUNCER_DB_HOST` to the **throwaway** DB hostname (never default to the production RDS endpoint in `infra/pgbouncer/pgbouncer.ini`).

---

## Production rebuild (disaster)

Only with explicit owner direction. Prefer snapshot restore when the goal is “get *this* host back.” If rebuilding from git onto a new instance:

1. Owner approves the new instance / static IP / DNS cutover plan in writing.
2. `AIDJOBS_BOOTSTRAP_ROLE=production` plus `--i-know-this-is-not-production` only when the hostname/IP checks are understood.
3. Decrypt real settings; do **not** leave `AIDJOBS_DISABLE_SCHEDULER=true` unless intentional.
4. DNS for `api.aidjobs.co` before relying on Caddy (`--with-caddy` / full `lightsail_https_sync.sh`).
5. Deeper SSH deploy-key / sudoers hardening remains **T8-07**.
6. Two units (S-5): `aidjobs-backend` (website, role `web`) and `aidjobs-crawler` (crawl program, role `crawler`). Bootstrap starts the crawler only after the website is healthy, and leaves it off while `AIDJOBS_DISABLE_SCHEDULER=true`. Confirm with `systemctl is-active aidjobs-backend aidjobs-crawler`. Do not start the crawler on a second host while the old host still crawls the same database. Checks and undo: `docs/runbooks/crawler-cutover.md`.

---

## Investigation gaps (fill on read-only inventory if needed)

Exact production Python install path, swap size, ufw vs Lightsail-only firewall, and `sshd` flags are still **(uncertain)** without a read-only host pass (lengths/paths/flags only). Bootstrap documents the **uv** method for rebuilds; measure on throwaway prove and adjust the script header if needed.
