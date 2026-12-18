# T1-03 — Server rebuild from the repository (investigate + plan)

**Date:** 19 December 2026  
**Scope:** Investigate + plan only. **No implementation build in this chat.** Docs-only PR.  
**Hard gates for every later build / ops step:**

- **Ask before any cloud or Lightsail resource** (throwaway instance, static IP, snapshot restore into a new machine, extra disk). Do not create or leave billable resources without an explicit owner phrase for that resource.
- No crawl, reindex, mass-close, or EIN apply.
- No host deletes (including T8-08 leftovers due 20 Dec — separate owner approval).
- **No T1-01 work** (release folders, deploy rollback, readiness gates beyond existing `/api/healthz`). Deploy path stays as today until T1-01 is named.

**Live tip at investigate:** `ce8f0019` (`origin/main`, PR #579 T2-06).  
**Debt row:** `technical-debt-plan.md` T1-03 (OP-01) — P0. Success criterion: *a throwaway server rebuilt from the repository serves `/api/healthz` with the right commit.*  
**Snapshots (D-11):** automatic snapshots already **On** for `aidjobs-backend` (**keep 7**). Confirm in monthly checklist (`debt-register.md`); do not change retention or turn off without owner decision. T1-03 does not re-decide D-11.

**Evidence basis:** repository + architecture docs + existing scripts only. **This investigation did not SSH into production** and did not dump `.env`. Categories marked **(uncertain)** need a later read-only host inventory (lengths/paths/flags only; never print secret values — use `node scripts/env_check.mjs NAME` for set/length/shape).

**Plan path:** `docs/architecture/t1-03-server-rebuild-plan.md`

---

## 1. Problem

Production Lightsail (`aidjobs-backend`, Singapore, 2 GB, static IP `47.131.100.91`) was assembled by hand during the AWS cutover (13 December 2026). Parts of that assembly live only on the host: settings, Python toolchain, SSH posture, TLS state, swap, firewall/networking, data directory contents, PgBouncer auth file, and systemd drop-ins. The repo already holds useful crumbs (`infra/lightsail/`, deploy scripts, PgBouncer installers, Deploy Lightsail Action) but there is **no single bootstrap** that turns a blank Ubuntu box into a serving peer of today’s host.

If the instance is lost, D-11 snapshots help recovery of *this* machine’s disk state; they do not prove the fleet can be rebuilt *from git*. T1-03 closes that gap additively.

---

## 2. Inventory — in-repo vs host-only

### 2.1 Already in the repository (reuse; do not invent parallel copies)

| Area | Path / artifact | Role today |
| --- | --- | --- |
| Systemd unit | `infra/lightsail/aidjobs-backend.service` | uvicorn on `127.0.0.1:8000`, `EnvironmentFile` → `.env` + optional `.deploy-env`, `AIDJOBS_DATA_DIR=/var/lib/aidjobs` |
| Data dir helper | `infra/lightsail/install-data-dir.sh` | Creates `/var/lib/aidjobs`, installs unit, restarts, loopback healthz |
| Caddy site | `infra/lightsail/Caddyfile` | `api.aidjobs.co` → loopback `:8000` |
| HTTPS sync | `apps/backend/scripts/lightsail_https_sync.sh` | Installs Caddy if missing; copies Caddyfile + unit; enable/reload |
| Deploy | `apps/backend/scripts/lightsail_deploy.sh` | ff-only `main`, `render_build.sh`, migrate apply/check, `.deploy-env` SHA, HTTPS sync, restart, healthz |
| Build | `apps/backend/scripts/render_build.sh` | Hash-locked pip install; requires locked Python (`apps/backend/.python-version` = **3.11.9**) |
| CI → host | `.github/workflows/deploy-lightsail.yml` | SSH with `LIGHTSAIL_SSH_PRIVATE_KEY`; defaults host/user |
| PgBouncer | `infra/pgbouncer/pgbouncer.ini`, `install-pgbouncer.sh`, cutover/rollback | Install package, CA, userlist from `.env`, systemd drop-ins |
| Env names | `.env.sample` | Names + comments; **no values** |
| Roles / migrations | `infra/roles/*`, `infra/migrations/*`, `scripts/migrate.py` | Schema/roles; migrate URL is host-only when set |
| Runbooks (adjacent) | `docs/runbooks/schema-migrations.md`, `docs/runbooks/restore-database.md` | Migrate and DB restore; **no server-rebuild runbook yet** (T1-11 overlap) |

### 2.2 Host-only or host-state (must be scripted or documented for rebuild)

**Confirmed from docs/scripts (live only on host or console):**

| Category | What | Notes |
| --- | --- | --- |
| Application secrets | `~/AidJobs/apps/backend/.env` (mode 600) | `AIDJOBS_DB_URL` (PgBouncer loopback in production), `ADMIN_PASSWORD`, `COOKIE_SECRET`, Resend / IndexNow / Google JSON, optional `AIDJOBS_MIGRATE_DB_URL` (direct RDS :5432), TLS-related names, etc. **Never commit values.** |
| Deploy SHA file | `apps/backend/.deploy-env` | Written by deploy (`AIDJOBS_GIT_SHA=…`); gitignored |
| PgBouncer secrets | `/etc/pgbouncer/userlist.txt` | Built from `.env` by install script; plaintext on disk (T8-08 notes this) |
| RDS CA copy | `/home/ubuntu/aws-rds-global-bundle.pem` → `/etc/pgbouncer/rds-global-bundle.pem` | Re-downloadable from AWS; path expected by install script |
| TLS certificates | Caddy data under `/var/lib/caddy` (typical) | Issued for `api.aidjobs.co`; needs DNS pointing at the instance |
| Data directory | `/var/lib/aidjobs` | Survives git pull; Google indexing state / durable queues (W-66) |
| Systemd drop-ins | `aidjobs-backend.service.d/deploy-env.conf`, `pgbouncer.conf`; `pgbouncer.service.d/restart.conf` | Created by deploy / PgBouncer install |
| Git working tree | `~/AidJobs` clone of private repo | First clone + credentials are not in-repo |
| Instance identity | Lightsail name `aidjobs-backend`, static IP, region Singapore | Console / API |
| Snapshots | D-11 automatic snapshots, keep 7 | Console setting; already On |
| Cutover leftovers | Pre-cutover dump / env backup paths (delete window **20 Dec 2026**) | T8-08 / debt-register; **out of T1-03 delete scope** |
| PgBouncer DB host | Endpoint hostname inside `infra/pgbouncer/pgbouncer.ini` | In-repo but **production-specific**; throwaway must use a **non-production** DB or a parameterized ini |

**Typically host-only (debt T1-03 wording); exact values unverified without SSH — treat as required bootstrap targets:**

| Category | Typical contents | Uncertainty |
| --- | --- | --- |
| Python 3.11.9 | How the host got exactly 3.11.9 (`deadsnakes`, `uv`, pyenv, etc.) and the `~/AidJobs/apps/backend/.venv` | **(uncertain)** — deploy *requires* an existing `.venv` before first `lightsail_deploy.sh` |
| Swap | Size / file vs partition; enables hiding OOM (T6-21 notes swap) | **(uncertain)** — size and enable method not in repo |
| Firewall | Lightsail Networking firewall and/or `ufw` / iptables: SSH 22, HTTP 80, HTTPS 443; deny direct `:8000` from public | **(uncertain)** — Lightsail console rules vs OS firewall |
| SSH hardening | `PasswordAuthentication`, root login, AllowUsers, deploy key vs personal key, `authorized_keys` | **(uncertain)** — T8-07 covers trust-chain hardening separately |
| OS packages | `caddy`, `pgbouncer`, build deps for pip wheels, `curl`, `git` | Partially covered by HTTPS sync + PgBouncer install |
| Hostname / timezone / unattended-upgrades | Operator preferences | **(uncertain)** |
| Logrotate extras | PgBouncer logrotate is in install script; others unknown | Partial |
| Private repo auth | Deploy key, HTTPS credential helper, or machine user for `git fetch` | **(uncertain)** — Actions uses a separate PEM for SSH *into* the host |

### 2.3 Explicitly out of inventory for this plan

- Changing production deploy semantics (T1-01).
- Deleting leftovers on the production host (T8-08 / 20 Dec obligation — separate ask).
- Pointing throwaway at production RDS without a written, owner-approved isolation plan (recommend **never**; use throwaway DB or scheduler-off stub).

---

## 3. Recommended design

### 3.1 Bootstrap script (additive)

**New:** `infra/lightsail/bootstrap-from-repo.sh` (name flexible; keep under `infra/lightsail/`).

**Idempotent, safe to re-run, prints no secrets.** Orchestrates existing scripts rather than replacing them.

Ordered phases (fail closed; each phase logs what it did):

1. **Preconditions** — Ubuntu user, sudo, internet; refuse if run as root; refuse if `AIDJOBS_ROOT` already looks like production without `--i-know-this-is-not-production` (or require an explicit `AIDJOBS_BOOTSTRAP_ROLE=throwaway|production`).
2. **OS packages** — `git`, `curl`, CA certs, build-essential as needed for locked wheels; install Caddy via existing `lightsail_https_sync.sh` path (or call it later).
3. **Python 3.11.9** — pin to `apps/backend/.python-version`; document and automate **one** install method (recommendation: **uv** or **deadsnakes** — pick in build PR after a 15-minute spike on Ubuntu 24.04 matching Lightsail blueprint; record the choice in the script header). Create `apps/backend/.venv` and run `render_build.sh`.
4. **Swap** — create a documented swapfile (recommend **1–2 GiB** on a 2 GB instance, matching “swap hides trouble” debt note) unless already present; make fstab entry.
5. **Firewall** — prefer **Lightsail Networking** rules documented in the runbook (22/80/443) **plus** optional `ufw` default-deny with the same ports if OS firewall is used; never open uvicorn `:8000` publicly.
6. **SSH hardening baseline** — disable password auth and root login *when* keys are confirmed present; do not lock the operator out. Deeper deploy-key / sudoers work stays **T8-07**.
7. **Repo** — clone or use existing `AIDJOBS_ROOT` (default `~/AidJobs`); checkout `main` at a named SHA for the prove step.
8. **Settings** — install `.env` from decrypted template (see §3.2); `chmod 600`; never echo contents.
9. **Data dir** — run `install-data-dir.sh` (or equivalent non-restart path on first boot before unit exists).
10. **PgBouncer** — download RDS global CA; parameterize or generate `pgbouncer.ini` **database host** from env (do not hard-require production endpoint on throwaway); run `install-pgbouncer.sh` against throwaway credentials.
11. **Caddy + unit** — `lightsail_https_sync.sh`. For throwaway without `api.aidjobs.co` DNS: support a **loopback-only / HTTP health** mode (healthz on `127.0.0.1:8000`) so prove does not steal production TLS.
12. **Deploy once** — `lightsail_deploy.sh` (or a thin “first boot” subset) so `.deploy-env` carries the commit SHA.
13. **Prove** — `curl` loopback `/api/healthz`; assert `status=ok` and `git_sha` matches expected tip (short or full, matching what health returns today).

**Do not:** crawl, migrate against production, reindex, or rewrite DNS for `api.aidjobs.co` as part of bootstrap defaults.

### 3.2 Settings template (encrypted / placeholders — no secrets in git)

**Recommendation (two layers):**

| Layer | In git? | Content |
| --- | --- | --- |
| **A. Placeholder template** | Yes | Extend `.env.sample` or add `infra/lightsail/env.template` listing **every** name production needs (including `AIDJOBS_MIGRATE_DB_URL`, `AIDJOBS_DATA_DIR`, TLS names). Values empty or obvious non-secrets (`AIDJOBS_ENV=production`). |
| **B. Encrypted transport** | Ciphertext **may** live outside git, or as a **throwaway-only** fixture with fake values | Use **[age](https://age-encryption.org/)** (simple, auditable). Owner holds the identity private key; public recipient key can be documented in `infra/lightsail/README.md`. Operator: `age -d -i … env.age > apps/backend/.env` on the new host over SSH, then shred the plaintext path handling. |

**Do not** commit production ciphertext. If CI needs a smoke test, use a **fixture `.env.age`** encrypted to a **test** age key checked into `infra/lightsail/testdata/` with dummy DB URLs and `AIDJOBS_DISABLE_SCHEDULER=true`.

**Alternative rejected for v1:** SOPS+AWS KMS (heavier; needs AWS IAM wiring before bootstrap exists). Revisit if age ops prove awkward.

**Secret check discipline:** after writing `.env` on a host, only `node scripts/env_check.mjs NAME` (set / length / URL shape). Never `cat` / `printenv` secrets into chat or logs.

### 3.3 Prove on throwaway (gated)

**Ask before any resource.** Exact resource ask comes after the bootstrap build merges (or can be a same-day ops ask after plan+build approval). Recommended phrase for the create step (build chat will refine):

> Approve create throwaway Lightsail instance for T1-03 prove (name `aidjobs-rebuild-drill`, Singapore, smallest Ubuntu, delete same day)

Prove outline (no production DNS cutover):

1. Owner creates instance + firewall 22/80/443 (or agent creates **only** after the phrase above).
2. Bootstrap from repo at known `main` SHA.
3. Install throwaway `.env`: point `AIDJOBS_DB_URL` at a **throwaway** Postgres (reuse T1-02 style drill DB **only** with a fresh owner ask) **or** a minimal empty DB + scheduler disabled so healthz still returns `ok` without serving production traffic.
4. Assert `GET http://127.0.0.1:8000/api/healthz` → `status: ok` and `git_sha` matches the SHA under test.
5. **Same-day delete** of throwaway instance (and any throwaway DB). Record result note like T1-02 Phase B.
6. Production `aidjobs-backend` untouched; no snapshot delete; D-11 keep 7 unchanged.

**Success criterion (debt plan):** throwaway rebuilt from repo serves `/api/healthz` with the right commit.

### 3.4 Snapshots (D-11)

Already **On**, keep **7**. T1-03 build only **re-confirms** in the result note / debt-register monthly checklist. No snapshot policy PR required unless confirmation finds drift.

### 3.5 Runbook (feeds T1-11)

Add `docs/runbooks/rebuild-server.md` in the bootstrap build PR (or a thin follow-up): when to use bootstrap vs restore-from-snapshot; age decrypt steps; throwaway prove checklist; “ask before any resource”; link to this plan.

---

## 4. PR slices (after this plan is approved)

| Order | PR | Contents | Risk |
| --- | --- | --- | --- |
| **0** | **This PR** | Plan doc only | Docs |
| **1** | Bootstrap + template | `bootstrap-from-repo.sh`, `env.template` (or `.env.sample` extension), `infra/lightsail/README.md`, optional age fixture + decrypt helper that never prints values, `docs/runbooks/rebuild-server.md` | Low–medium (additive scripts) |
| **2** | Ops prove | **No merge required** if prove is pure cloud ops against already-merged scripts; write `docs/architecture/t1-03-prove-result-YYYY-MM-DD.md` in a small docs PR after delete | Hosted resource — **ask first** |
| — | **Not in T1-03** | T1-01 deploy folder switch / rollback; T8-07 deploy trust chain; T8-08 leftover deletes; production DNS moves | Deferred / separate |

Independent review: treat **PR1** as security-adjacent (SSH hardening, firewall, secret handling) → **always** independent review per ledger conventions.

---

## 5. Collisions and non-goals

| Item | Rule |
| --- | --- |
| **T1-01** | Out of scope. Do not change `lightsail_deploy.sh` release semantics, health readiness (DB/index), or CI-gate-on-deploy. Bootstrap may *call* today’s deploy script as-is. |
| **T2-06 / T2-07 / other TD** | No shared file edits beyond optional ledger one-liners owned by control room. |
| **Production host deletes** | Forbidden in T1-03 (20 Dec leftovers need their own approve). |
| **Crawl / reindex / EIN** | Forbidden. Throwaway `.env` sets `AIDJOBS_DISABLE_SCHEDULER=true`. |
| **PgBouncer production endpoint** | Keep production `pgbouncer.ini` host as today; bootstrap for throwaway must parameterize DB host (envsubst or generate-from-URL) so a rebuild drill cannot silently aim at live RDS without intent. |

---

## 6. Risks

| Risk | Mitigation |
| --- | --- |
| Bootstrap locks operator out of SSH | Harden only after key login proved; keep Lightsail console/serial as break-glass; test on throwaway first |
| Accidental production DNS / TLS | Throwaway prove uses loopback healthz; no change to `api.aidjobs.co` |
| Accidental production DB | Throwaway credentials only; scheduler off; migrate URL unset unless owner asks |
| Secrets enter git | Placeholder template only; gitleaks; age ciphertext for live secrets stays off git |
| Python install drift (≠ 3.11.9) | `render_build.sh` already fails closed; bootstrap must install exact version |
| Swap / firewall assumptions wrong | Build PR documents measured throwaway values; optional read-only production inventory (flags only) before claiming production parity |
| Cost leak from forgotten throwaway | Same-day delete; name prefix `aidjobs-rebuild-drill`; owner confirm delete in result note |
| Overlap with snapshot restore | Document: snapshot restore recovers *this* disk; bootstrap proves *from repo*; both remain |

---

## 7. Investigation gaps (fill during build, still ask before SSH if reading production)

1. Exact Python install method and path on `aidjobs-backend`.
2. Swap presence and size.
3. Firewall: Lightsail console rules vs `ufw` status.
4. `sshd_config` hardening flags (yes/no only).
5. How `git fetch` authenticates on the host (deploy key fingerprint only).
6. Whether `/var/lib/aidjobs` must be seeded for healthz `search_index: ready` on a cold box (healthz may report not-ready until index builds — prove criterion is debt’s **commit + health ok**; document index readiness separately if needed).

---

## 8. Owner approvals

| Step | Phrase |
| --- | --- |
| **Approve this plan → build PR1** (bootstrap script + settings template; still ask before any throwaway resource) | **Approve build T1-03 (bootstrap script + settings template; ask before any throwaway resource)** |
| Create throwaway instance (later) | Separate phrase naming the instance (see §3.3) |
| Create throwaway DB if used (later) | Separate phrase (T1-02 style) |
| Merge of any PR | Named head SHA (ledger rule) |
| Delete leftovers on production | Not part of T1-03 |

Approving the plan covers building PR1, independent review, and review fixes. It does **not** create cloud resources and does **not** merge.

---

## 9. Stop line (this chat)

- Plan file written.
- Docs-only PR opened; CI green.
- **STOP — no merge.**
- **No Lightsail / AWS resources created in this investigation.**
)
