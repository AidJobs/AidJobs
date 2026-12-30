# Workday Apply URL fix plan

**Status:** Done, 4 December 2026 (PR #343 reader Live + approved backfill 102 + PR #345).  
**Criticality:** was high — live Workday Apply links omitted `/{site}` until the backfill.

## Verdict (investigation)

| Question | Answer |
| --- | --- |
| Is Apply URL construction **centralised**? | **No.** Each reader builds `apply_url` itself. Persist / validate / upsert store or gate the value; they do not reshape paths. |
| Is this a Workday-only construction bug? | **Yes, among live sources.** Confirmed structural: `_apply_url(host, externalPath)` never prefixes the board **site** that `workday_board` already parses for the CXS search POST. |
| Are other ATS families broken the same way? | **No matching path-prefix bug found** on Greenhouse, Workable, Jobvite, SuccessFactors (Plan / EBRD / CEB / British Council jobs2web), BambooHR, Lever, Teamtailor, Personio, UN careers, UNICEF Clinch samples. Soft-closed / bot-challenge / method-405 noise is separate (see Out of scope). |

## Evidence (Verified, 4 December 2026)

Public search census: **1,437** open jobs.

| Family (by apply host) | Count | Shape / probe note |
| --- | --- | --- |
| Workday (`*.myworkdayjobs.com`) | **101** | **101/101** path starts with `/job/` (missing site). Nature 76 + WRI 25. Probes: hard **404** or Workday rate-limit **429**; browser on WRI without site → `community.workday.com/invalid-url`. Same path with `/WRI/` → HTTP **200**. |
| UN careers | 465 | Sample OK |
| UNICEF Clinch | 228 | Sample OK (bots often see WAF; visitors differ) |
| Workable | 134 | Sample OK |
| British Council (jobs2web) | 96 | Sample OK |
| SuccessFactors (Plan / EBRD / …) | 73 | Sample OK |
| Greenhouse | 58 | Mostly OK; occasional soft-closed (“has been filled”) |
| Other ATS / own-site | rest | Jobvite / Lever / Teamtailor / BambooHR / Personio samples OK; iCIMS often **405** on script GET (browser may open); Clinton Foundation **403** to bots but page loads in browser |

Code path: `apps/backend/crawler_v2/workday.py` — `jobs_from_workday_page` unpacks `host, _tenant, _site` and **discards `_site`**; `job_from_workday_item(item, host)` → `_apply_url(host, path)`. Live boards: Nature `…/ExternalCareers`, WRI `…/WRI`. Tests currently assert the broken `…/job/` shape.

Identity risk: `canonical_hash` includes `apply_url`. A reader-only fix without rewriting stored URLs **and** hashes would make the next Nature/WRI crawl create **duplicates** (new URL keys ≠ old hashes). `UNCHANGED_ON_MATCH` keeps `canonical_hash` on match, so a re-crawl alone cannot heal identity.

## Fix (central for Workday only — do not invent a shared Apply-URL framework in this step)

1. Change `_apply_url(host, site, external_path)` to build  
   `https://{host}/{site}{externalPath}`  
   when `externalPath` is a same-host relative path starting with `/` (reject `://`, `//`, empty, off-host).  
   If `externalPath` already begins with `/{site}/` (any case), do not double-prefix.
2. Pass `site` from `jobs_from_workday_page` into `job_from_workday_item`.
3. Update unit tests (fixture parse, off-host rejection, **Nature/WRI-shaped** boards, no double-prefix, locale board URLs still yield the site segment only).
4. No contract / persist / validate changes in this PR unless a test proves matching needs a helper used only by the backfill script.

## Backfill (required; not optional)

Script (new, same style as other backfills): dry-run default; `--apply` only after approval.

- Scope: non-deleted jobs whose `apply_url` host is `*.myworkdayjobs.com` and whose path’s first segment is `job` (case-insensitive).
- Site: from the job’s source `careers_url` / source URL via existing `workday_board` (Nature → `ExternalCareers`, WRI → `WRI`). Skip and report any row whose source is not a recognised Workday board.
- Updates: `apply_url`, `canonical_hash` (same `write_key` / heuristics the crawler uses for Workday), `updated_at` only.
- Dry-run prints count, per-source counts, and every old → new URL (or a capped list plus full CSV under `apps/backend/scripts/` gitignored if huge — prefer full list at ~101 rows).
- Before `--apply`: `pg_dump` of `jobs` to the user’s backup folder; verify with `pg_restore --list`.
- After `--apply`: dry-run shows 0; spot-check ≥5 Nature + ≥5 WRI fixed URLs (HTTP 200, not invalid-url); public search Apply links on those jobs.
- Remove temporary `AIDJOBS_APP_DB_URL` from the vault after apply (same operating rule as other backfills).

## Order of operations (must follow)

1. User approves **this plan**.  
2. Build + PR (reader + tests + backfill script + ledger note). Independent review; user names head and approves merge.  
3. User confirms **Render Live** on the merge tip (**before** any Nature/WRI crawl and before backfill).  
4. Dry-run backfill as `aidjobs_readonly` (`transaction_read_only=on`); show the plan.  
5. User approves `--apply`; run as `aidjobs_app` after dump.  
6. Records PR: production note + close the Decisions waiting row for this item.  
7. Fast-forward main folder; delete merged branch.

Do **not** backfill before Live: the next crawl would rewrite Apply URLs back to the broken shape (or create duplicates if hashes were already rewritten).

## Out of scope (recorded, not this PR)

| Item | Why later |
| --- | --- |
| Closed-banner / soft-404 expiry (Greenhouse “filled”, employer closed copy) | Needs contract §6 plan (already parked). Taken up by the per-job confirmation rule (contract §6 amendment of 31 December 2026) for unconfirmed jobs only |
| Periodic Apply-link health job | Useful after Workday is fixed; separate design (rate limits, WAF false positives). Taken up by the per-job confirmation rule (contract §6 amendment of 31 December 2026) for unconfirmed jobs only |
| iCIMS 405 / Clinton 403 on script GET | Not visitor-facing construction bugs |
| Centralising all readers’ Apply URL builders | Unnecessary for this defect; high scope |
| Generic JSON `id→url` invent / `save_jobs` listing fallback | Medium risk in code review map; **no live open-job evidence** in this census — own investigate if it appears |

## Safeguards

- No production crawl, no “Run due sources”, no Nature/WRI crawl as part of this step unless the user explicitly asks after Live.  
- Backfill touches only Workday rows matching the bad path shape.  
- Never print secrets; use vault + `env_check` pattern.  
- Never stage diagnose / link-heuristics forbidden files.

## Acceptance

- New Workday parses produce `https://{host}/{site}/job/…`.  
- All tests green; old `…/job/` assertion gone.  
- After Live + approved backfill: **0** active Workday rows with path starting `/job/`; sample Apply clicks reach the employer job page, not Workday invalid-url.  
- No duplicate Nature/WRI rows created by the next scheduled crawl (spot-check counts / identity).
