# Lightsail host — bootstrap from the repository (T1-03)

Additive scripts so a blank Ubuntu Lightsail box can become an AidJobs backend peer **from git**. Snapshots (D-11) recover *this* disk; bootstrap proves rebuild *from the repository*.

**Plan:** `docs/architecture/t1-03-server-rebuild-plan.md`  
**Runbook:** `docs/runbooks/rebuild-server.md`

## What lives here

| Path | Role |
| --- | --- |
| `aidjobs-backend.service` | website systemd unit (uvicorn on `127.0.0.1:8000`, role `web`, 800M) |
| `aidjobs-crawler.service` | crawl program systemd unit (role `crawler`, 500M); see `docs/runbooks/crawler-cutover.md` |
| `crawler-undo.conf` | drop-in that puts the website back on role `all` |
| `Caddyfile` | `api.aidjobs.co` → loopback `:8000` |
| `install-data-dir.sh` | `/var/lib/aidjobs` + unit sync + healthz |
| `bootstrap-from-repo.sh` | Ordered bootstrap phases (OS, uv/Python 3.11.9, swap, firewall notes, SSH baseline, settings, unit, optional PgBouncer/deploy/prove) |
| `env.template` | Every production backend env **name** (placeholders only) |
| `decrypt-env.sh` | `age -d` into `.env` mode 600; never prints values |
| `testdata/` | Dummy `throwaway.env.example` only (no private keys / no `.age` in git) |

Related (elsewhere): `apps/backend/scripts/lightsail_deploy.sh`, `lightsail_https_sync.sh`, `lightsail_units.sh`, `infra/pgbouncer/*`.

## Hard gates

- **Ask before any** Lightsail/AWS resource (throwaway instance, static IP, throwaway DB).
- Do not crawl, reindex, mass-close, or apply EIN as part of bootstrap.
- Do not SSH-modify production without a separate owner ask.
- Do not change automatic snapshot policy via API (D-11: **On**, keep **7** — confirm in `docs/architecture/debt-register.md` monthly checklist).
- T1-01 deploy/rollback semantics are out of scope; bootstrap may *call* today’s deploy script as-is.

## Bootstrap (throwaway-shaped default)

On the host as `ubuntu` (never root):

```bash
export AIDJOBS_BOOTSTRAP_ROLE=throwaway
export AIDJOBS_ROOT="$HOME/AidJobs"   # after cloning the private repo
cd "$AIDJOBS_ROOT"
# Install real settings first (age) — see below — or fill env.template carefully.
bash infra/lightsail/bootstrap-from-repo.sh --prove
```

Useful flags: `--dry-run`, `--with-pgbouncer`, `--with-deploy`, `--skip-ssh-harden`, `--expected-sha <sha>`.  
Throwaway defaults to **loopback-only** (healthz on `127.0.0.1:8000`); do not point DNS for `api.aidjobs.co` at a drill host.

Python pin: **uv** installs the exact version in `apps/backend/.python-version` (currently **3.11.9**), then `render_build.sh`.

## Age decrypt (settings transport)

Production ciphertext stays **off git**. Operator holds the age identity private key.

```bash
# On the new host (paths are examples):
bash infra/lightsail/decrypt-env.sh \
  --identity ~/aidjobs-age-identity.txt \
  --ciphertext ~/env.age \
  --output ~/AidJobs/apps/backend/.env \
  --check AIDJOBS_DB_URL ADMIN_PASSWORD COOKIE_SECRET AIDJOBS_DISABLE_SCHEDULER
```

- Output mode **600**; script never `cat`s the file.
- Shape-only checks: `node scripts/env_check.mjs NAME`.

### Documented recipient (owner)

Publish the **public** recipient key in your private ops notes (not required in this README until an owner key exists). Encrypt with:

```bash
age -r '<age1...public-recipient>' -o env.age apps/backend/.env
```

### Local age identity (never commit)

Generate an age identity on the operator machine (`age-keygen -o …`). **Do not** commit private keys or production ciphertext. `testdata/throwaway.env.example` is plaintext dummies only; see `testdata/README.md` for an optional local encrypt/decrypt smoke.

## Snapshots (D-11)

Automatic snapshots for `aidjobs-backend` are already **On** (keep **7**). T1-03 only reconfirms; it does not change retention or turn snapshots off.
