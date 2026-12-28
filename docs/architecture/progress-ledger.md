# AidJobs — progress ledger (active)

**Purpose:** Short handover for agents. Production facts: `current-state.md`. Settled D-IDs: `decisions.md`. Historical narrative: `ledger-archive/` (do not read first). W-number resolver: `ledger-w-index.md`.

---

## How to resume

1. Read `docs/architecture/current-state.md`, then this file’s **### Now** tip only.
2. Current order (tech-debt / USA-first, from 15 December 2026): `docs/architecture/technical-debt-plan.md` + **Now**; the owner-approved close-out plan `docs/architecture/td-closeout-plan-2026-12-26.md` (26 December 2026) sets the current waves and merge queue. Growth plan §7 is on hold (D-1); its design rules (sections 4.1–4.6) still apply.
3. Check git before acting: `git status -sb`, `git log -1 origin/main`, `gh pr list --state open`.
4. Follow **Operating conventions** below.
5. When a step finishes, update **Now** / short **Done** here (and the UX plan for UX steps) in the same PR or the next docs PR.
6. Start each stage in a new chat; this active ledger + `current-state.md` are the handover. History lives under `ledger-archive/`.

### Operating conventions

These describe how the work is run. The architecture rules are in the contract.

- Approvals (decided by the user, 3 November 2026): the user approves starting an investigation, then the plan, then the merge. "Approve" covers the step it answers and nothing more.
  - **Approving a plan covers building it:** the branch, the pull request, the independent review where the rule below asks one, and fixing what the review finds. The agent comes back before the merge only if the plan itself has to change.
  - **Approving a merge names the exact head commit,** because merging redeploys production. It also covers deleting the merged branch afterwards, once it is confirmed in `main`.
  - Live-check records go into the next pull request, never a pull request of their own.
- Parallel work (decided by the user, 3 November 2026):
  - While a pull request waits for its review, CI or the Lightsail deploy Action, the agent investigates the next step read-only, so its plan is ready when the current step merges.
  - At most two streams change code at once, in separate areas, each on its own branch in its own working copy. Production takes one merge at a time, each with its own live check. **Amended by the user on 14 December 2026 for the technical-debt period: up to three streams** (the technical-debt plan, section 4.2, names the three code areas and the rules that keep them apart); production still takes one merge at a time. **Orchestration (D-17):** one control-room chat + one execution chat; multiple agents inside the execution chat when scopes do not collide.
  - Read-only research may run in the background; it changes nothing in the repository or in production.
  - A design demo on a branch that is never merged (W-51, the employer side) does not count toward the streams: it changes no production code and has its own working copy (decided by the user, 3 November 2026).
- Group small work of the same risk class into one pull request, proposed in the plan (decided by the user, 3 November 2026). Security-boundary changes (sign-in, sessions, keys, the fetch policy, the public surface) stay in pull requests of their own.
- Records (decided by the user, 3 November 2026): this ledger keeps the current state and one line per merged pull request ("Done"); a step's record in a plan document is about 10 lines (what changed, the evidence, any result change, what is left); the pull request's description holds the full detail.
- Independent reviews by risk (decided by the user, 3 November 2026), each by a separate read-only agent in an isolated clone:
  - **Always:** security boundaries (the fetch policy, sign-in, sessions, secrets, the public surface); anything that writes or deletes data in bulk, or changes crawl locks, run ownership, or expiry; database schema changes; dependency or build changes that reach production; large plans before they are built; contract amendments.
  - **Self-review, CI, and tests shown to fail on the old code:** small low-risk code changes, admin display fixes, test-only changes.
  - **None:** docs-only pull requests (live records, ledger updates) and branch tidy-ups.
  - A re-review only when the fixes to a review's findings change logic, not for wording or added tests.
  - Each review is limited to about 35 minutes, reruns only the tests the change touches after each mutation, and reports what it has when time runs out.
- Work happens on a branch, through a pull request into `main`. Do not push `main` directly.
- **Production Amplify tracks `main` and auto-deploys on push (restored 26 December 2026 by #609). After every merge, confirm a new Amplify production row with the squash SHA on `aidjobs-frontend`. A missing row on `aidjobs-frontend` is a stop and report, not a repair: the live site keeps serving the previous Active deployment; do not Create deployment unless the owner names it. Merging deploys the backend when backend paths change.** Amplify Gen 3 production (`aidjobs-frontend`, us-east-1) tracks `main`. GitHub commit statuses stay empty even on successful Amplify deploys; the proof is the Amplify production row. Amplify Gen 3 does not skip by path, so every `main` merge (docs, backend, website) rebuilds `aidjobs-frontend`; the 21 December skip-by-path goal stays open; do not use skip markers (they also skip GitHub CI). Spare app `aidjobs-frontend-2` has deploy-on-push off (26 December 2026) and should create no row on merge. GitHub Action `Deploy Lightsail` SSHs to the Singapore Lightsail instance when `main` changes under backend-related paths (or on manual `workflow_dispatch`), runs `apps/backend/scripts/lightsail_deploy.sh` (ff-only pull, `render_build.sh`, systemd restart), and checks `/api/healthz`. Confirm the Action is green and `git_sha` on health matches `main` when backend paths changed. Merge only with explicit approval. Required Actions secret: `LIGHTSAIL_SSH_PRIVATE_KEY` (instance PEM). Optional: `LIGHTSAIL_HOST` / `LIGHTSAIL_USER` (defaults `47.131.100.91` / `ubuntu`). Render's former "On Commit" auto-deploy is retired; the Render service was suspended 12 December 2026.
- **Netlify is no longer used.** Its free credits ran out on 23 October 2026 and the user deleted the site the same day. Vercel previews no longer build. Pull-request checks are CI. Live checks use `https://www.aidjobs.co` after merge (UX plan, method step 4).
- After a merge: confirm `origin/main`, CI on `main`, whether Amplify created a production deployment, and the Lightsail deploy Action (when backend paths changed). Then fast-forward local `main`. A missing Amplify production row with the squash SHA on `aidjobs-frontend` is a stop and report, not a repair: the live site keeps serving the previous Active deployment; do not Create deployment unless the owner names it.
- Do not crawl production, write to the jobs database, or reindex search unless the user asks for that step.
- Admin checks (decided by the user, 1 November 2026): the agent never signs in, so a check that needs a signed-in admin is the user's sign-in, with the read-only browser guard on whenever the agent uses an admin page. A change to the admin gets its tests plus one production check after merging; a signed-in check on www after merge for high-risk admin changes (sign-in, or anything that deletes or writes in bulk) that change the frontend, said so in the plan. Pull-request previews no longer build. Since 3 November 2026 (the user's decision), the signed-in production check is asked for only when a page's behaviour or data can change; a backend-only change to error messages is checked without a session. The user signs out after each check.
- A read-only database check must enforce read-only and prove it: after `psycopg2.connect`, call `conn.set_session(readonly=True)`, then run `SHOW transaction_read_only` and stop unless it returns `on`. The connection option `-c default_transaction_read_only=on` alone is ignored through the Supabase pooler (found 24 October 2026, UX-04).
- Commits must be authored by the GitHub account `AidJobs` (`git config user.name AidJobs`, `git config user.email 241161196+AidJobs@users.noreply.github.com`, set in this repository only).
- Never write a secret into a tracked file: passwords, keys, connection strings, and tokens live only in Lightsail (host `.env`), GitHub Actions deploy secrets, Amplify environment settings, or the user's machine. The unused Vercel project may still hold old settings while it is kept as the fallback. Supabase is paused and unused. Documentation uses placeholders. CI's gitleaks job fails a pull request that adds one; a value that reaches git must be rotated, because removing it from a file does not remove it from history (W-30). The agent never prints a secret's value: checks report lengths, matches, or fingerprints only.
- Commit only the files the step names. Never stage `apps/backend/scripts/diagnose_enrichment_bias.py` or `tests/test_link_heuristics.py`. Both carry unrelated Pyright-ignore comments and stay modified and unstaged.
- The local shell is PowerShell on Windows. Use `@" "@` here-strings for commit messages, not bash heredocs. `gh --jq` filters with spaces break in PowerShell; pipe JSON to `ConvertFrom-Json` instead.
- Local tests run from `apps/backend` with `.venv311\Scripts\python.exe` (since 3 November 2026): Python 3.11.9, the version CI and Render use, from uv's own folder (`%APPDATA%\uv\python`), with `requirements-test.txt` installed hash-checked except `uvloop` (no Windows build), plus `colorama` 0.4.6, which `pytest` needs on Windows and the Linux lock does not list. The folder is git-ignored. Set `AIDJOBS_DISABLE_SCHEDULER=true`, and run the exact CI Ruff and pytest lists from `.github/workflows/ci.yml`. Local runs count 5 more passing tests and 5 fewer skips than CI, from the git-ignored saved pages. To rebuild it: `uv venv --python <that Python 3.11.9> apps/backend/.venv311`, then `uv pip install --require-hashes --no-deps -r <requirements-test.txt without its uvloop entry>` and `uv pip install colorama==0.4.6`. The old `.venv` (Python 3.14) lacks packages and is not used for tests. The `.txt` requirement files are locks for Linux and Python 3.11.9, compiled by `apps/backend/scripts/lock.sh` from the `.in` files (README, "Backend dependencies").
- Saved career pages live in gitignored `raw-html/`. Tests that read them skip on CI. Never commit them.

---

## Open work

### Now

**Technical-debt plan — in execution (from 15 December 2026).** USA-first (D-1). Orchestration (D-17): control-room + one execution chat; parallel agents inside when scopes do not collide. **Repository tip `be4983ea` (PR #632 C-5; prior #635 S-6 `7b57c14d`, #631 X-3 `57c2a59a`, #637 C-4 `25be3390`, #636 S-3 `2a6df1ef`, #634 C-3 promote `af362869`, #633 S-2 promote `f7d0bad9`, #628 S-2 `bc9fa2a8`, #627 C-3 `47f2b45d`, #626 C-1 promote `20b00c3d`, #629 X-2 `02a3237d`, #625 W1 `79474b7a`, #624 S-1 `d4d09485`, #623 C-1 `2b5268eb`, #621 Q-6 `3ecf7658`, #622 X-1 `4ed966fe`, #620 C-2 `6f12e589`, #619 Q-4 `ecd75b5e`, #618 T-1 `5ede4dba`, #615 Q-3 `4fd22932`, #616 Q-1 `b987555c`, #617 Q-5 `4bd2d738`, #614 Q-2 `e0ea903f`, #613 DOC-1 `8f4a61ac`, #612 `2b3c5d91`).** healthz `git_sha` is `be4983ea` (#632, live after the restart at 28 December 2026 11:13 IST). Production frontend is Amplify Gen 3 `aidjobs-frontend` (us-east-1), Amplify Pro (USD 20 a month, overage off); canonical `https://www.aidjobs.co`; apex 308 to www (D-12, 24 December 2026). **Amplify Git auto-deploy is working (restored; twenty-one merges in a row confirmed, #609–#629):** #625 `ios2z4q16d`, #629 `mv7x08hcyj`, #626 `740s206518`, #627 `v8ex2v6y2m` and #628 `snhti0y6gp`, all Active, no new app2 row (control room); rows for the 28 December merges (#633, #634, #636, #637, #631, #635, #632) and for DOC-2 are to be confirmed by the control room. #613–#624 each created an `aidjobs-frontend` production row with its squash SHA and no `aidjobs-frontend-2` row (control room, 27 December 2026; #624 = `5ic473su8l`, Active). Earlier: the #612 squash merge (docs-only) created `aidjobs-frontend` `hvrit098mi` (source `2b3c5d9`) and no app2 row; the #611 squash merge (docs-only, 2026-12-26T08:20:29Z, 13:50 IST) created `aidjobs-frontend` `ks8g2b56cv` (source `37e3bb9`, 36 s), Active, serves www, and **no** row on `aidjobs-frontend-2` (still `e8jhzwitd5`) — app2 deploy-on-push off is proven. Earlier: the #609 squash merge (2026-12-25T19:44:37Z, 26 Dec 01:14 IST) created production rows on both apps from Git with no console click — `aidjobs-frontend` `zhly91w15e`, spare `aidjobs-frontend-2` `a3c6r81si0`. The #610 squash merge (docs-only, 2026-12-26T07:22:04Z, 12:52 IST) did the same — `aidjobs-frontend` `1w2y39viow` (12:52:55–12:53:21 IST), Active, serves www; `aidjobs-frontend-2` `e8jhzwitd5` (12:52:39–12:52:47 IST). **App2 deploy-on-push off (26 December 2026, 13:24 IST, owner-approved):** `aws amplifygen3 env edit --app aidjobs-frontend-2 --env production --deploy-on-push disable` run with the local AWS CLI (CloudShell was blocked by account verification); app2 now `["main"]` / no trigger, `aidjobs-frontend` unchanged (`["main"]` / `["PUSH"]`); re-enable with `--deploy-on-push enable` only if the owner names it. App2 stays a spare: Git connected, tracks `main`, serves `e8jhzwitd5`, no domain, noindex. Only `aidjobs-frontend` auto-deploys on merge now. AWS CLI details (path, `aws login` profile): `current-state.md`; the root session was signed out by the control room on 26 December 2026 (`aws logout --profile aidjobs-amplify-preview`; `get-caller-identity` then failed with "Unable to load a existing login session"). #605, #606, #607 and #608 (after the 25 December reconnect, Result B) created no row; app2 was created 25 Dec 22:51 IST by console Create-and-Deploy (setup row `iy4aswnkgp`, not a push proof); no `main` push between app2 creation and #609. Cause unproved (app2 creation refreshing the shared Git connection, or AWS recovering the push path); aws-amplifygen3/amplifygen3#162 still open with no AWS reply. GitHub commit statuses stay empty on successful deploys; proof is the Amplify production row with the merged SHA. App2: same repo, PR previews off, no database, no custom domain; DNS stays only on `aidjobs-frontend`; both `*.amplify.app` hosts send noindex and canonical www. Amplify Gen 3 has no pause and no path skip: every `main` merge (docs, backend, website) rebuilds `aidjobs-frontend`; 21 December skip-by-path goal stays open; do not use skip markers (they also skip GitHub CI). Rejected (recorded in `current-state.md`): pausing/disconnecting app2 to test the cause, another reconnect, GitHub App reinstall, GitHub Actions deploy workflow, CLI/zip deploy, Business Support+ trial, Vercel fallback, region move. Vercel Git is disconnected; the Vercel project stays as the fallback until the owner decides to remove it. Catalogue rebuild Done (N=385 / M=58; hubs live). T1-02 Phase B; D-11 snapshots on. Brand: hiring and talent platform. **Short current state:** `current-state.md`. **Calendar:** `debt-register.md` (**20 Dec obligation closed:** server temp deletes Done 20 Dec, owner-approved; **first scheduled weekly backup confirmed 27 Dec** — task result 0, `aidjobs-aws-20261227-100001.dump` 10,052,661 bytes with jobs and sources, S3 upload 10:01:53 IST, age check OK; the 20 Dec scheduled run had failed on a busy port 15432). **Close-out follow-ups** collected during the waves: `debt-register.md`. **Done:** C-5 quieter reject logging, raw HTML only when the listing changed (#632); S-6 Google delete notices capped and expiring (#635); X-3 old enrichment deleted (#631); C-4 fewer detail downloads for saved Oracle / Cornerstone / Greenhouse jobs (#637); S-3 process role and signals, running as role `all` (#636); C-3 promote, trigger narrowed on production (#634); S-2 promote, three tables created, scheduler lease live (#633) — all 28 Dec, results in "Merges 28 December 2026 (night and morning)" below; S-2 held tables, lease guard, Google file lock (#628); C-3 bulk read and one sightings write, trigger held (#627); C-1 promote, index built and verified (#626); X-2 Meilisearch part 1 with T8-11 and T3-04 part 1 (#629); W1 edge cache (#625; frontend only); S-1 (#624); C-1 held index (#623); Q-6 (#621); X-1 (#622); C-2 (#620); Q-4 after INV-1 (#619); T-1 (#618); Q-3 (#615); Q-1 (#616); Q-5 (#617); Q-2 (#614); DOC-1 (#613); first scheduled weekly backup confirmed (27 Dec); tech-debt close-out plan approved by the owner (26 Dec; `td-closeout-plan-2026-12-26.md`); Step 1 live server measure (26 Dec, read-only — keep the 2 GB server; T6-05 12h/48h leftover closed, replaced by the Amplify cache check; catalogue revalidate hook found, 361 of 362 calls 200; T6-18 Greenhouse / Workday-480 / 40-page rows not a problem; live faults: daily crawl-health mail 403 every day since at least 19 Dec, paused-source retry `uuid = text` every loop, 138 website 429s); docs catch-up after #611 + 20 Dec backup inventory (#612; Amplify `hvrit098mi`, no app2 row); docs catch-up after #610, app2 no-row proof (#611); app2 deploy-on-push off (26 Dec, local AWS CLI); docs catch-up, second auto-deploy (#610); Amplify Git proof / auto-deploy restored (#609); post-reconnect proof, Result B (#608); comment-only trigger (#607); docs catch-up (#606); docs catch-up (#605); T6-26 (#604); T6-23 (#602); T2-08 PR2 (#600); docs catch-up (#599); T2-08 PR1 (#596); T8-03 / T6-08 (#595); T6-05 ISR follow-up (#598). **Now:** the **tech-debt close-out plan** (owner approved 26 December 2026; `td-closeout-plan-2026-12-26.md`) is in execution. Waves 0 and 1 are done (DOC-1, INV-1, Q-1 to Q-5, T-1, plus Q-6); Wave 2 so far: C-2, X-1, S-1, C-1 (held index), W1, X-2, C-1 promote, C-3 and S-2 merged on 27 December (afternoon results in the "Merges 27 December 2026 (afternoon)" section below); the evening PRs all merged on 28 December between 03:09 and 11:13 IST under the owner's approval of 28 December 2026 (Part 1 merge order, rebase rule (a) to (d), after-merge checks): S-2 promote #633, C-3 promote #634, S-3 #636, C-4 #637, X-3 #631, S-6 #635, C-5 #632 (results in the "Merges 28 December 2026 (night and morning)" section below). **No schema migration is held now:** C-1, S-2 and C-3 are all applied on production. Live comparisons still pending: C-4 (next Oracle / Cornerstone / Greenhouse crawls against the baseline saved 05:19 UTC), C-5 (daily raw-HTML growth; reject rows per hour), S-6 (first Google notify after the deploy). **Open PRs (Part 2, built, none merged):** S-4 #640 (`14d0de72`; `crawl_worker.py`, not started anywhere; needs a `ci.yml` rebase), R-1 #641 (`4018d3ba`; catalogue fingerprint; review in progress, with three decisions for the owner), X-4 #639 (`7ce9e4f4`; dormant extractor part 1), X-5 #638 (`fd3a6aa4`; unused website files and admin proxies; needs a rebase after X-3); R-2 is being built on top of R-1. DOC-2 (this docs PR) is open; on merge confirm the `aidjobs-frontend` row with the squash SHA and no app2 row. **Then next:** the rest of the merge queue in plan section 6, one at a time — S-4 (#640), then the S-5 cutover (own approval, quiet time), R-1 (#641), R-2, C-6, C-7, C-8, R-3 (production approval), R-4, X-4 (#639), X-5 (#638), X-6 to X-8, DOC-3, P-1 then P-2, the lane F splits, DOC-4, then the employer wave. Alongside: any further host delete (only `/tmp/hz.json` is a candidate; the PgBouncer rollback `.env` backup stays) needs a separate approval naming exact paths. **Parked unless the owner names them:** T1-01; T1-03 throwaway prove; T2-09 D-18 visible Remote/Hybrid UI; Vercel project removal; app2 deletion; IAM permissions for the CLI profile. No crawl / reindex / mass-close / EIN re-apply / host deletes unless asked.

#### Close-out Wave 1 and early Wave 2 results (recorded by DOC-2, 27 December 2026)

Squash SHAs and merge times checked against `origin/main` and GitHub; Amplify rows confirmed by the control room. Times are IST.

| PR | Item | Squash | Merged | Live result |
| --- | --- | --- | --- | --- |
| #613 | DOC-1 (docs) | `8f4a61ac` | 26 Dec 23:08 | Amplify row; no app2 row |
| #614 | Q-2 paused retry | `e0ea903f` | 26 Dec 23:11 | Merged and deployed; result per its PR live check (not restated here) |
| #617 | Q-5 warm restart | `4bd2d738` | 26 Dec 23:23 | Startup facts pass 87 s before, about 1 s after |
| #616 | Q-1 rate limits | `b987555c` | 26 Dec 23:36 | Merged and deployed; result per its PR live check (not restated here) |
| #615 | Q-3 false updates | `4fd22932` | 26 Dec 23:47 | Merged and deployed; result per its PR live check (not restated here) |
| #618 | T-1 crawler tests | `5ede4dba` | 27 Dec 00:19 | Tests only; found the closing-date bug (Q-6) and the double-encoded password (S-1) |
| #619 | Q-4 mail User-Agent | `ecd75b5e` | 27 Dec 02:02 | Daily crawl-health mail sent with `http_status=200` at 05:30 IST on 27 December; the 403 is fixed. INV-1 cause: missing User-Agent (urllib's default `Python-urllib` was refused by Resend) |
| #620 | C-2 typed ids | `6f12e589` | 27 Dec 02:13 | Health scores identical before and after |
| #622 | X-1 unused AI modules | `4ed966fe` | 27 Dec 02:24 | No `ImportError` after the deploy |
| #621 | Q-6 ISO closing dates | `3ecf7658` | 27 Dec 02:35 | No bad deadlines in the data (read-only check) |
| #623 | C-1 held index + page plan | `2b5268eb` | 27 Dec 02:46 | Deploy listed the held file; `pending_active=[]`; index not applied |
| #624 | S-1 connection reuse | `d4d09485` | 27 Dec 02:57 | Database logins about 150–200 an hour before, about 30–40 an hour after; hourly `[db_pool]` summaries 26 logins / 130 reuses, then 31 / 172, `wait_timeouts=0` |

- **Amplify:** #613–#624 each created an `aidjobs-frontend` production row (#624 = `5ic473su8l`, Active) and no `aidjobs-frontend-2` row. With #609–#612 that is sixteen auto-deploys in a row; no app2 row since #611.
- **Weekly backup (27 December 2026, control room, read-only):** scheduled task result 0; `aidjobs-aws-20261227-100001.dump`, 10,052,661 bytes, contains `jobs` and `sources`; S3 upload at 10:01:53 IST; age check OK. This closes the 20 December obligation (the 20 December scheduled run had failed on a busy port 15432; that dump came from a manual rerun).
- **W1 cache-key proof (#625 body; plan item W1 is written without its hyphen in this file, `AGENTS.md` and `current-state.md`, because the docs checker reads "W", hyphen, number as a ledger W-ID; read-only, 27 December 2026 about 02:10–02:25 IST):** the Amplify edge cache key on www includes the full query string (case-sensitive; repeated parameters are distinct keys) and excludes cookies. `X-Amplify-Cache` (Hit/Miss) is the signal; CloudFront's `X-Cache` says Miss on every request, hits included.
- **CI fix on `main`:** #614 also fixed the dated `test_search_indexing.py` test that started failing by the real clock on 22 December (the last `main` CI run, 23 December, failed, and so did every backend PR); it now pins `_utc_now`.

#### Merges 27 December 2026 (afternoon)

One merge at a time, each with the owner naming its head (owner approval of 27 December 2026). Every merge: `main` CI green; healthz `git_sha` = squash SHA where backend paths changed; `/api/db/status` ok; a 10-minute journal read with no tracebacks and no new errors. Amplify rows for these merges are confirmed by the control room.

| PR | Item | Squash | Merged | Deploy | Live result |
| --- | --- | --- | --- | --- | --- |
| #625 | W1 edge cache for no-text public search; skip a fresh home soft refresh | `79474b7a` | 14:06:53 IST (08:36:53 UTC) | Frontend only; no backend deploy (healthz stayed `d4d09485`); new build serving 14:10:45 IST | Same filter-only search (nonce) Miss (Age 0), then Hit (Age 5), then Hit with a cookie (Age 8); `country=US` Miss then Hit (total 753), `country=KE` Miss then Hit (total 63), `Country=US` Miss (its own entry); free text `no-store`, Miss twice; `/api/search/nope` 404 `no-store`; no `set-cookie` on any answer. Journal: 29 lines, 0 tracebacks |
| #629 | X-2 Meilisearch part 1, with T8-11 (T3-04 part 1) | `02a3237d` | 14:18:51 IST (08:48:51 UTC) | Backend and frontend; Deploy Lightsail success; healthz `02a3237d` | Search 200 (total 2,433), facets 200; `/api/search/status` `{"enabled":false,"error":"Meilisearch not configured"}`; `/api/admin/search/init`, `/search/reindex` and `/meilisearch/sync` now 404; `/admin`, `/admin/setup`, `/admin/login` 200 (login gate; page content not checked without a session). Warm start 0.2 s. Journal: 146 lines, 0 tracebacks (one known Google quota warning). **T8-11 and T3-04 part 1 Done** |
| #626 | C-1 promote (`idx_jobs_source_id` built on deploy) | `20b00c3d` | 14:34:54 IST (09:04:54 UTC) | Backend; deploy log `apply` / `ok c1_jobs_source_id_index.sql`, `held_listed=0`, `applied_rows=21`, `pending_active=[]`; healthz `20b00c3d` | Pre-merge check (09:03 and 09:04:44 UTC): no transaction older than 15 s; index absent. Read-only verify: `CREATE INDEX idx_jobs_source_id ON public.jobs USING btree (source_id)`, valid and ready, one index of that name, tracking row `applied` 09:05:13 UTC, `EXPLAIN` uses a Bitmap Index Scan on it. Journal: 73 lines, 0 tracebacks |
| #627 | C-3 one bulk read and one sightings write (trigger held) | `47f2b45d` | 19:06:21 IST (13:36:21 UTC) | Backend; `held_listed=1` (`c3_jobs_tsv_trigger_columns.sql`), `pending_active=[]`, nothing applied; healthz `47f2b45d` | Rebased after #626 (head `fd25ae56` → `f563d350`; the owner approved the wider test-file resolution with an independent review): range-diff changed only `test_migrate_runner.py`, the held README, the manifest and the baseline header. Trigger unchanged on production; 0 of 5,859 jobs with out-of-date search text (13:40 UTC). VillageReach crawl 13:55 UTC: 6 of 6 active jobs seen within 2 hours; crawl log found 7, inserted 0, updated 1 (as before). Journal: 91 lines, 0 tracebacks (one NRDC `robots.txt unreachable` warning, seen since 20 December) |
| #628 | S-2 held safety tables, lease guard, Google state file lock | `bc9fa2a8` | 19:25:34 IST (13:55:34 UTC) | Backend; `held_listed=2` (C-3, S-2), `pending_active=[]`, nothing applied; healthz `bc9fa2a8` | Rebased after #627 (head `2c8dcfd2` → `9ecdc63e`, same owner rule): only held-list assertions and list/comment lines changed; S-2 code, SQL and other tests identical (patch-ids match). After restart one "Scheduler lease: no scheduler_lease table … runs without a lease, as before" line, then "Scheduler started"; Google state file rewritten with its `.lock`, no `.tmp` left. Journal: 124 lines, 0 tracebacks, two known Google quota warnings, two 404s for removed public job ids |

Notes from the afternoon: the gh CLI on the execution PC switched its active account to a non-owner account between merges (one merge refused, then retried as AidJobs); the merge helper now switches to and checks the AidJobs account before every merge. Review nits left for the C-3 promote PR: a `test_migrate_runner.py` assertion reads the hand-written baseline header wording (`Unapplied (held; C-3`), which the next baseline refresh will change, and the C-3 refuse test needs its decoy rewrite when C-3 moves to `[active]`. Local test database `aidjobs_c3_test` dropped (owner-approved). X-3 (old enrichment) was opened as #631 (merged 28 December, below).

#### Merges 28 December 2026 (night and morning)

Owner approval of 28 December 2026: the Part 1 merge order, the rebase rule (a) to (d) for PRs that needed a rebase, and the after-merge checks. Each PR merged one at a time; the gh account was checked to be AidJobs before every merge; no merge between 05:00 and 06:00 IST (work paused 04:04–10:36 IST). After every merge: `main` CI green; Deploy Lightsail success; healthz `git_sha` equal to the squash SHA; `/api/db/status` ok; a 10-minute journal read with no tracebacks and no new errors; then the PR's own live check. Each rebase below names its old and new head, the only lines its range-diff changed, and the independent review result. Amplify rows for these merges are to be confirmed by the control room.

| PR | Item | Squash | Merged | Deploy | Live result |
| --- | --- | --- | --- | --- | --- |
| #633 | S-2 promote: create `scheduler_lease`, `catalogue_signals`, `crawl_requests` | `f7d0bad9` | 03:09:52 IST (27 Dec 21:39:52 UTC) | Head `18570da5`. Deploy log only `ok s2_safety_tables.sql`; manifest absorbed 15, active 7, held listed 1; `applied_rows=22`, `pending_active=[]` | Pre-merge, read-only: `dbmasteruser` has REFERENCES; no long transactions; 0 running crawls; 0 `crawl_locks`; the three tables absent; C-1 applied. Verify: the three tables exist with 10 indexes; `aidjobs_app` select/insert/update/delete and `aidjobs_readonly` select on each; tracking row `applied` 21:40:07 UTC; lease row `crawl_scheduler` held by the running process (role `all`), renewed about every 60 s; log "Scheduler started" then "lease acquired". Journal 21:40–21:50 UTC: 83 lines, 0 tracebacks, no errors or warnings. Crawls continued (IMPACT Initiatives 22:05 UTC: 61 found, 2 updated) |
| #634 | C-3 promote: narrow the search-text trigger | `af362869` | 03:34:51 IST (22:04:51 UTC) | Rebased `2c0418bd` → `1be90d8c` (range-diff: manifest, held README, baseline comments, `ci.yml` assertions and test lines only; review PASS). Deploy log only `ok c3_jobs_tsv_trigger_columns.sql`; active 8, held listed 0; `applied_rows=23`, `pending_active=[]` | Hard stops re-run read-only at 03:34 IST: production trigger equal to the baseline; 0 of 5,861 jobs with out-of-date search text. Verify: trigger now `BEFORE INSERT OR UPDATE OF title, org_name, description_snippet, mission_tags … jobs_tsv_update()`, enabled; tracking row 22:05:06 UTC; out-of-date search text 0. Journal 22:05–22:15 UTC: 99 lines, 0 tracebacks; one Google Pacific-day quota warning and four HTTP 422s, both seen before (36-hour comparison). Six existing jobs were updated after the change (IMPACT Initiatives ×2, Prosper Global, One Acre Fund ×3), all with correct search text; the database keeps no title history, so a title change in particular cannot be proved read-only; the whole-table out-of-date count stayed 0 |
| #636 | S-3 process role and signals | `2a6df1ef` | 03:47:02 IST (22:17:02 UTC) | Rebased `3191145c` → `f2f28b03` (range-diff: `test_db_roles.py` `GRANTED_AHEAD_OF_CODE` and assertion lines only; application code byte-identical; review PASS). Restart 22:17:18 UTC | The old process released the lease; "process role: all"; one "Scheduler started"; lease acquired. `/crawl/status` (read from the database, read-only): running true; pool `global_max` 1, available 1; due 0, locked 0, in flight 0, waiting 0; scheduler source `lease` with the holder's pid and role `all`. Journal 22:17–22:27 UTC: 106 lines, 0 tracebacks, one known Google quota warning, 32 answers 200. Prosper Global crawled 22:22 UTC under the new process |
| #637 | C-4 fewer detail downloads for saved Oracle / Cornerstone / Greenhouse jobs | `25be3390` | 10:37:57 IST (05:07:57 UTC) | Three test-only reviewer nits added first, head `630f924f` → `fc2cc134` (+79/−3, tests only; review PASS with mutation checks): a refusal on a rotation read stops reads and leaves the listing incomplete (Oracle and Cornerstone); a Cornerstone advert 404 or empty body on a rotation row; one test renamed to `test_rotation_reads_stay_within_the_cap_and_the_cap_leaves_the_listing_complete`. Restart 05:08:14 UTC | Journal 05:08–05:18 UTC: 102 lines, 0 tracebacks, no errors or warnings, 32 answers 200. Baseline saved 05:19 UTC (read-only) for the crawl comparison: Cornerstone 2 sources, 50 active jobs, all with descriptions (313,616 characters), crawls 210–390 s; Greenhouse 51 sources, 685 jobs, all with descriptions (5,114,530 characters); Oracle 1 source (AGRA), 0 active jobs; no active UNDP source; 0 duplicate groups. **Comparison pending** after the next Oracle / Cornerstone / Greenhouse crawls (next Cornerstone crawl 29 December 12:02 UTC by `next_run_at`; Project Hope 31 December) |
| #631 | X-3 old enrichment deleted | `57c2a59a` | 10:50:29 IST (05:20:29 UTC) | Rebased `383bcf61` → `8511df8d` (range-diff: one `ci.yml` list line; review PASS) | Deleted modules absent on the server. The first restart did a one-off full title-facts rebuild (about 85 s before the scheduler started; one "startup pass still running after 30 s" warning), because X-3 edited two comments in `core/sector_classifier.py` and the facts rules version hashes that file; no 503s; the next restart (S-6) was a 0.2 s warm start. Journal 05:20–05:30 UTC: 93 lines, 0 tracebacks, 43 answers 200 |
| #635 | S-6 Google delete notices capped and expiring; one connection; token cached | `7b57c14d` | 11:01:02 IST (05:31:02 UTC) | Rebased `985c7de1` → `78fa5a31` (range-diff: context lines only; the module docstring hand-merged to keep S-3's paragraph; review PASS: no send path bypasses S-3's `sends_notices_here()`). Restart 05:31:21 UTC, warm start 0.2 s | Journal 05:31–05:42 UTC: 93 lines, 0 tracebacks, no warnings, 31 answers 200. **S-6's own checks pending** the first Google notify after the deploy: at 05:42 UTC the state file `/var/lib/aidjobs/search_indexing_google.json` was still 50,441 bytes from 04:37 UTC, with its `.lock` and no `.tmp`; the "dropped … Google delete notice(s)" line has not appeared yet |
| #632 | C-5 only new rejects logged, in one batch; raw HTML stored only when the listing changed | `be4983ea` | 11:13:06 IST (05:43:06 UTC) | Rebased twice, `03a5b78a` → `7510af24` → `3b4f56ed` (range-diff: one `ci.yml` list line each time; reviews PASS). Restart 05:43:27 UTC, warm start | Journal 05:43–05:53 UTC: 81 lines, 0 tracebacks; none of "Rejects not logged", "Error logging rejects", "Stored listing not noted", "Page not stored"; 35 answers 200. Reject rows repeating an open reject after the deploy: 0. Raw-HTML folder 35 MB, no `*.listing.json` notes yet. **Daily growth comparison pending** |

- **Amplify (control room):** #625 `ios2z4q16d`, #629 `mv7x08hcyj`, #626 `740s206518`, #627 `v8ex2v6y2m`, #628 `snhti0y6gp`, all Active; no new `aidjobs-frontend-2` row. Rows for #633, #634, #636, #637, #631, #635, #632 and the DOC-2 merge are to be confirmed by the control room.
- **Part 2 PRs opened (built only, not merged):** X-5 #638 (`fd3a6aa4`): unused website files, 11 admin proxies, the Backfill button and `packages/`; the root `package.json` and lock file are **kept**, because `amplify.jsonc` runs `npm ci` at the root and CI and the T6-26 test need them (removing them is its own owner-approved step, proven on an Amplify preview); review PASS WITH NITS; two test count lines conflict with X-3, so it needs a rebase; after both: 34 route files, 27 admin route folders, 30 handlers. X-4 #639 (`7ce9e4f4`): dormant extractor part 1, 18 files deleted; nine `pipeline/` files kept because `simple_crawler` imports `pipeline.integration`, which already fails to import (circular import) and falls back; review PASS WITH NITS. S-4 #640 (`14d0de72`): `crawl_worker.py`, not started anywhere; review PASS WITH NITS; `ci.yml` list conflicts, so it needs a rebase. R-1 #641 (`4018d3ba`): catalogue fingerprint; review in progress; decisions for the owner: the 6-hour refresh swap without the revalidate hook, the loader sorted by id, and an extra hook after the `drop_ids` swap. R-2 is being built on top of R-1.
- Follow-ups from these merges (S-5 unit settings, S-4 / X-4 / X-5 nits, the title-facts rules version hashing comments, the C-3 promote test-name nit, local Windows test quirks, the pending live comparisons): `debt-register.md`, close-out follow-ups.

### Open W-IDs (pointers)

Full essays live in `ledger-archive/` and resolve via `ledger-w-index.md`. Open or recurring items agents still cite:

| W-ID | Note | Where |
| --- | --- | --- |
| W-58 | Tech-debt plan / TD-00 record | `technical-debt-plan.md`; archive growth-plan stream |
| W-57 | Supabase → Lightsail DB (Done cutover; egress notes historical) | `current-state.md`; archive |
| W-41 | Coverage unlock / ReliefWeb Pillar B (appname received; path when asked) | archive `growth-plan-w.md` |
| W-51 | Employer-side demo (branch never merges) | archive `employer-side-w.md` |
| W-54 | Role-content survey (later waves parked) | archive |

---

## Done (recent)

Full Done table: `ledger-archive/done.md`. Recent merges on the tech-debt path:

| When | Item | Tip / PR |
| --- | --- | --- |
| 28 Dec 2026 | C-5 only new rejects logged, in one batch; raw HTML stored only when the listing changed | `be4983ea` #632 |
| 28 Dec 2026 | S-6 Google delete notices expire after 14 days, cap 600; one connection; token cached | `7b57c14d` #635 |
| 28 Dec 2026 | X-3 old enrichment modules, scripts and batch proxy deleted | `57c2a59a` #631 |
| 28 Dec 2026 | C-4 fewer detail downloads for saved Oracle / Cornerstone / Greenhouse jobs; UNDP page plan | `25be3390` #637 |
| 28 Dec 2026 | S-3 process role and signals; production runs as role `all` | `2a6df1ef` #636 |
| 28 Dec 2026 | C-3 promote: search-text trigger narrowed on production | `af362869` #634 |
| 28 Dec 2026 | S-2 promote: `scheduler_lease`, `catalogue_signals`, `crawl_requests` created; scheduler lease live | `f7d0bad9` #633 |
| 27 Dec 2026 | S-2 held safety tables (created by #633, 28 Dec), scheduler lease guard, Google state file lock | `bc9fa2a8` #628 |
| 27 Dec 2026 | C-3 one bulk read and one sightings write per source; search-text trigger narrowing held (applied by #634, 28 Dec) | `47f2b45d` #627 |
| 27 Dec 2026 | C-1 promote: `idx_jobs_source_id` built on production (valid) | `20b00c3d` #626 |
| 27 Dec 2026 | X-2 Meilisearch dead path part 1 (T3-04 part 1, T8-11) | `02a3237d` #629 |
| 27 Dec 2026 | W1 edge cache for no-text public search; skip a fresh home soft refresh (frontend only) | `79474b7a` #625 |
| 27 Dec 2026 | S-1 connection reuse inside `db_connect` (T6-15); logins from about 150–200 to about 30–40 an hour | `d4d09485` #624 |
| 27 Dec 2026 | C-1 held `jobs.source_id` index; page plan reads "description is blank" only | `2b5268eb` #623 |
| 27 Dec 2026 | Q-6 ISO closing dates read correctly | `3ecf7658` #621 |
| 27 Dec 2026 | X-1 delete six unused `core/` modules (T3-03) | `4ed966fe` #622 |
| 27 Dec 2026 | C-2 `source_health` compares ids as uuid | `6f12e589` #620 |
| 27 Dec 2026 | Q-4 crawl-health mail User-Agent; mail sent 200 at 05:30 IST | `ecd75b5e` #619 |
| 27 Dec 2026 | T-1 safety-net tests for orchestrator and simple_crawler | `5ede4dba` #618 |
| 26 Dec 2026 | Q-3 no false updates from listing-only crawls | `4fd22932` #615 |
| 26 Dec 2026 | Q-1 website bucket limit, 429 log by bucket, job-route limits and cache | `b987555c` #616 |
| 26 Dec 2026 | Q-5 warm restart (facts pass from 87 s to about 1 s) | `4bd2d738` #617 |
| 26 Dec 2026 | Q-2 paused-source retry `uuid[]` cast; re-pause after one failure | `e0ea903f` #614 |
| 26 Dec 2026 | DOC-1 close-out plan, Step 1 results, owner decisions, #612 | `8f4a61ac` #613 |
| 26 Dec 2026 | Docs catch-up after #611 + 20 Dec backup inventory; Amplify `hvrit098mi`, no app2 row | `2b3c5d91` #612 |
| 26 Dec 2026 | Docs catch-up after #610; app2 deploy-on-push off | `37e3bb91` #611 |
| 26 Dec 2026 | Docs catch-up after #609; second auto-deploy on both apps | `f4276029` #610 |
| 26 Dec 2026 | Amplify Git proof on app2 created; both apps auto-deployed (restored) | `3c2dcb82` #609 |
| 25 Dec 2026 | Post-reconnect Amplify Git proof; Result B; no production row | `222471e5` #608 |
| 24 Dec 2026 | Comment-only Amplify Git trigger; no production row | `2a336fba` #607 |
| 24 Dec 2026 | Docs catch-up after missed #605 Amplify publish | `d286467c` #606 |
| 24 Dec 2026 | Docs catch-up after #604 | `7bb01699` #605 |
| 24 Dec 2026 | T6-26 Amplify Gen 3 host support; www live on Amplify | `ea83b571` #604 |
| 20 Dec 2026 | T6-23 ISR caching close-out | `f74130f5` #602 |
| 20 Dec 2026 | T2-08 PR2 persist apply-link health + admin review | `cd540fef` #600 |
| 20 Dec 2026 | Docs catch-up after T2-08 PR1 / T8-03 / T6-05 | `e0b6e642` #599 |
| 19 Dec 2026 | T2-08 PR1 apply-link health DDL (`last_checked_at` / `link_status` empty; no probe backfill) | `2424b7e7` #596 |
| 19 Dec 2026 | T8-03 / T6-08 delete unused public AI search routes (parse/autocomplete 404; facets kept) | `7fc0ef46` #595 |
| 19 Dec 2026 | T6-05 ISR quota: revalidate 21600 / sitemap 3600 + catalogue hook | `b8144d98` #598 |
| 19 Dec 2026 | T6-05 ISR / Hobby write-quota plan | `0520b8b7` #597 |
| 19 Dec 2026 | T8-03 plan: delete unused public AI search routes | `28086e0d` #594 |
| 19 Dec 2026 | T2-08 plan: persist apply-link health + admin review | `95541f33` #593 |
| 19 Dec 2026 | Docs catch-up after T6-04 / T8-09/T8-10 | `916be616` #592 |
| 19 Dec 2026 | T6-04 visitor vs edge rate limits (app-first; Caddy untouched) | `2d2271e8` #591 |
| 19 Dec 2026 | T8-09/T8-10 feedparser bytes + apply_url http(s) allowlist | `4fb270d9` #590 |
| 19 Dec 2026 | T2-09 slice A work_modality field + detection + score harness (D-18 prep; no public Remote UX) | `0b5eba2c` #585 |
| 19 Dec 2026 | T1-03 Phase A bootstrap + template (throwaway prove still gated) | `b5a76dbd` #586 |
| 19 Dec 2026 | T6-03 landing catalogue warming 503 + Retry-After | `d579f51a` #584 |
| 18 Dec 2026 | T2-06 source health empty/drop, infra class, weekly paused retry | `ce8f0019` #579 |
| 18 Dec 2026 | T2-07 D-8 identity safeguards | `2a6a4c45` #578 |
| 18 Dec 2026 | T7-03 debt-register (calendar + P0/P1 queue) | see `debt-register.md` |
| 18 Dec 2026 | T7-01b ledger archive + W-index + docs checker | `7dd0fbbf` #574 |
| 18 Dec 2026 | T6-06 sitemap index (`/sitemap.xml` → sitemapindex) | `875fbae6` #572 |
| 18 Dec 2026 | Brand lockup refresh | `c1e1bcda` #573 |
| 18 Dec 2026 | T7-01a current-state + decisions stubs | `29cd6b5e` #570 |
| 18 Dec 2026 | T6-06 sitemap feed + generateSitemaps children | `42c158db` #571 |
| 18 Dec 2026 | T1-07 PR2 frontend CI typecheck/stub build | `98f9d3a4` #569 |
| 18 Dec 2026 | T1-07/08 PR1 typecheck/goldens/stub | `465649c1` #568 |
| 18 Dec 2026 | T2-03 schedule catalogue rebuild | `87db391c` #567 |
| 17 Dec 2026 | Gate 8 FK + Slice D path; catalogue rebuild N=385/M=58 | see `current-state.md` |

Gate status / completion criteria (historical): `ledger-archive/gate-and-completion.md`.

---

### Known and deliberately left alone

- UNICEF job `596188` has two rows, because UNICEF renamed it and the link changed. Fixing it would mean an identity redesign, which the contract rules out.
- The two Pyright files stay modified and unstaged.
- **Opportunity Intelligence** (user, 5 December 2026): three-layer classification (Employment Type · Opportunity Format · Characteristics) parked for later; do not start until volume is large and the user asks. Full record: `docs/architecture/opportunity-intelligence-plan.md`.

---

## Decisions waiting on the user

Historical table (many rows Done): `ledger-archive/decisions-waiting-legacy.md`. Settled D-IDs: `decisions.md`. Still open / parked (short):

| Decision | Status | Pointer |
| --- | --- | --- |
| T1-02 hosted-recovery drill (throwaway resource) | Needs own approve before any resource | `technical-debt-plan.md` T1-02 |
| Parked product notes (ReliefWeb path when asked; shareable landing URLs; USA brand-fit; desktop search placement; home/landing wording apply) | Record only until each is picked up | `brand-positioning.md`; UX-25; coverage-unlock Pillar B |
| Apply-link Layer B schedule / soft-404→expiry | Parked; own approve each | apply-link plans |
| Opportunity Intelligence | Parked until volume + ask | `opportunity-intelligence-plan.md` |
| Monthly Dependabot accepted-risk review | Through 1 Feb 2027 | security plan stage 3A |
| Oxfam GB WAF / ICRC other lists / platform readers | As before; each own approve | W-39; W-20; W-19/W-38/W-41 |

---

## Terms used in this project

- **`thin_vacancy`**: a link that looks like a job but carries no location, deadline, or contract type. Rejected.
- **`no_qualifying_family`**: an ordinary page link with nothing that marks it as a vacancy. Rejected.
- **`root_careers_page`**, **`social_profile`**, **`vendor_badge`**: a careers home page, a social media link, or a "powered by" badge. Rejected.
- **NC**: `consecutive_nochange` in the admin, the number of crawls in a row that saved nothing.
- **`HTTP 0`**: the crawler received no response at all, for example a timeout, connection error, or a request blocked by the fetch policy.
- **Suppressed, or hidden**: `deleted_at` is set by an admin. A recrawl never clears it.
- **Expired**: a lifecycle state (`status` and `expired_at`). Expiry by passed deadline is live since PR #145; expiry by absence waits for counting crawls.

---

## Archive pointer

Historical narrative (tip preamble, legacy current state, full Done, open-work W essays, growth/employer streams, pre-2026-11 Archive): **`docs/architecture/ledger-archive/`** — see `ledger-archive/README.md`. Do not treat it as the first read.
