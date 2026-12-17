# T1-02 Phase B result — 17 December 2026

**Agent A (execution chat). Create was approved; drill did not complete.**

Owner phrase received: `Approve create throwaway Lightsail DB aidjobs-restore-drill (Phase B)`.

Follows `docs/runbooks/restore-database.md` Phase B and readiness note `docs/architecture/t1-02-phase-b-readiness-2026-12-17.md`.

---

## Outcome: blocked before create — no paid resource left running

| Criterion | Result |
|---|---|
| Throwaway DB `aidjobs-restore-drill` created | **No** |
| Name ≠ `aidjobs-db` | N/A (nothing created) |
| Wall-clock restore time | N/A |
| jobs / sources counts | N/A |
| Personal tables in weekly dump | N/A (Phase A still stands: 0) |
| Throwaway deleted same day | N/A (never created) |
| Approx cost for hours run | **$0** (no Lightsail DB billed) |
| Production `aidjobs-db` / backend `.env` | **Untouched** |

**No half-created Lightsail database exists.** Production was not pointed at a drill database. No crawl, reindex, or jobs write.

---

## What was tried (serious attempts, in order)

1. **AWS CLI v2 installed** on this PC via winget: `aws-cli/2.44.2` at `%LOCALAPPDATA%\Programs\Amazon\AWSCLIV2\aws.exe` (was missing from PATH before).
2. **Credentials check**
   - `%USERPROFILE%\.aws\credentials` — absent.
   - SSO cache: registration client present (expires 2026-12-31); **Kiro access token expired 2026-10-03** — unusable.
   - SecretStore vault `AidJobsLocal`: `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` present.
3. **Vault keys vs Lightsail** — `sts get-caller-identity` succeeded as IAM user `aidjobs-backup-uploader` (account `097040011453`). `lightsail:GetRelationalDatabases` → **AccessDeniedException** (put-only S3 uploader; no Lightsail rights). Process env keys cleared afterwards.
4. **Production server** `ubuntu@47.131.100.91` — SSH with existing Lightsail key works; **no `aws` CLI** and no `~/.aws` on the host.
5. **Browser / console fallback**
   - Cursor IDE browser: signed in as account **UNFYND** / `097040011453`, but Lightsail / CloudShell / IAM SPAs show **"Unable to load content"** (firewall/proxy blocking console content domains). CDP `fetch` to Lightsail/console credential endpoints also **Failed to fetch**.
   - Desktop Chrome / Edge opened to Singapore console → redirected to **IAM sign-in**; no Lightsail-capable session on those browsers. Agent does not have (and must not invent) the console password.

---

## Exact blocker

**No Lightsail-capable programmatic credentials on this PC, and the signed-in Cursor browser cannot load or call Lightsail APIs. Desktop browsers need a fresh AWS console sign-in.**

Until one of the unlocks below is done, Phase B create/restore/delete cannot proceed without inventing success.

---

## Owner unlock (any one)

1. Sign into AWS in **Edge or Chrome** (account that can manage Lightsail), open Singapore Databases, reply **`console ready`**, and re-run Phase B; or  
2. Put **Lightsail-capable** IAM access keys in vault `AidJobsLocal` (or configure AWS SSO / `~/.aws` profile) and say re-run; or  
3. Create `aidjobs-restore-drill` yourself in the console (PostgreSQL 17, Standard 1 GB, private, Singapore), paste endpoint + master user **out of band** (not in chat), and ask the agent to restore/verify/delete only.

Dump still ready: `C:\Users\DELL\aidjobs-backups\weekly\aidjobs-aws-20261213-195838.dump` (7,080,402 bytes); S3 copy verified in readiness note.

---

## W-64 paragraph (paste into ledger)

**T1-02 Phase B (17 December 2026):** Owner approved create of throwaway Lightsail DB `aidjobs-restore-drill`. Agent A installed AWS CLI v2.44.2 and tested vault keys (`aidjobs-backup-uploader`) — S3 put-only, **AccessDenied** on Lightsail. SSO/Kiro token expired; no `~/.aws` credentials; production server has no AWS CLI. Cursor console session is signed in but Lightsail/CloudShell SPA content and API fetches fail (firewall). Desktop browsers require IAM sign-in. **No throwaway DB was created; cost $0; production untouched.** Phase B remains open pending Lightsail-capable login or console hand-off. Write-up: `docs/architecture/t1-02-phase-b-result-2026-12-17.md`.
