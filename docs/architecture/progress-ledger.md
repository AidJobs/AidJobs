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
- Admin checks (decided by the user, 1 November 2026): the agent never signs in, so a check that needs a signed-in admin is the user's sign-in, with the read-only browser guard on whenever the agent uses an admin page. A change to the admin gets its tests plus one production check after merging; a signed-in check on www after merge for high-risk admin changes (sign-in, or anything that deletes or writes in bulk) that change the frontend, said so in the plan. Pull-request previews no longer build. Since 3 November 2026 (the user's decision), the signed-in production check is asked for only when a page's behaviour or data can change; a backend-only change to error messages is checked without a session. The user signs out after each check. **The admin sidebar does a full page load, so the read-only browser guard must be installed again after navigating** (recorded 29 December 2026).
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

**Technical-debt plan — in execution (from 15 December 2026).** USA-first (D-1). Orchestration (D-17): control-room + one execution chat; parallel agents inside when scopes do not collide. **Repository tip `1d118a22` (PR #665 contract amendment for the per-job rule; prior #663 P-1 scale test harness `d59d4322`, #662 end-date removal `ce69d7f0`, #659 C-8 cadence `cabbd4f1`, #664 DOC-3 `f9007bad`, #660 C-7 daily task `72ca124c`, #661 docs `a924a7f8`, #657 X-7 cleanup `1b85f9ac`, #649 R-3 promote `e7ef249f`, #656 C-6 `1c45e32f`, #653 D-7 re-check repair `d221f7f5`, #654 mail split `bc74212b`, #658 docs `3455b923`, #644 S-5 crawler cutover `81aa3ca1`, #655 docs `a69f9260`, #652 description loop `ad9917ff`, #650 X-8 `101deb9d`, #647 R-4 `019405b0`, #651 CI test fix `fefd9f38`, #646 docs `b2b1ece5`, #645 X-6 `01ce53d6`, #643 R-3 `21d6f638`, #638 X-5 `414cdabb`, #639 X-4 `35f37e73`, #640 S-4 `4dbff140`, #642 R-2 `7e86a81b`, #641 R-1 `ac7e7dc5`, #630 DOC-2 `b67578a2`, #632 C-5 `be4983ea`, #635 S-6 `7b57c14d`, #631 X-3 `57c2a59a`, #637 C-4 `25be3390`, #636 S-3 `2a6df1ef`, #634 C-3 promote `af362869`, #633 S-2 promote `f7d0bad9`, #628 S-2 `bc9fa2a8`, #627 C-3 `47f2b45d`, #626 C-1 promote `20b00c3d`, #629 X-2 `02a3237d`, #625 W1 `79474b7a`, #624 S-1 `d4d09485`, #623 C-1 `2b5268eb`, #621 Q-6 `3ecf7658`, #622 X-1 `4ed966fe`, #620 C-2 `6f12e589`, #619 Q-4 `ecd75b5e`, #618 T-1 `5ede4dba`, #615 Q-3 `4fd22932`, #616 Q-1 `b987555c`, #617 Q-5 `4bd2d738`, #614 Q-2 `e0ea903f`, #613 DOC-1 `8f4a61ac`, #612 `2b3c5d91`).** healthz `git_sha` is `cabbd4f1` (#659, merged 31 December 2026 02:18:34 IST). The backend now runs as two units: `aidjobs-backend` (role `web`) and `aidjobs-crawler` (role `crawler`). Production frontend is Amplify Gen 3 `aidjobs-frontend` (us-east-1), Amplify Pro (USD 20 a month, overage off); canonical `https://www.aidjobs.co`; apex 308 to www (D-12, 24 December 2026). **Amplify Git auto-deploy is working (restored; fifty-two merges in a row confirmed, #609–#647, #649–#658, #660, #661 and #664 including DOC-2 #630):** #660 `e8rq04hg9t`, #664 `tpb29l60x9` (Active), both succeeded, no new app2 row (still `e8jhzwitd5`) (control room, 31 December 2026); #654 `rsa847kcox`, #653 `256eckxvnk`, #656 `kb67j54az8`, #649 `ms19dxe7lv`, #657 `18mhdc7vee`, #661 `m6213www65` (Active), all succeeded with the right SHA, no new app2 row (still `e8jhzwitd5`) (control room, 30 December 2026); #644 `agt36a5ms8`, #658 `n7jhk19gru` (Active), no new app2 row (control room, 30 December 2026); #647 `6hw9u1p1jq`, #650 `65n9d9zad3`, #652 `cjimluij1g`, #655 `bhszgvv61t` (Active), no new app2 row (control room, 30 December 2026); #643 `sz2srar9l2`, #645 `uoq72yauqk`, #646 `bhgrnedia8`, #651 `8zsa5zj29u` (Active), no new app2 row (control room, 29 December 2026); #641 `y84i8osnzz`, #642 `jmyltxwhow`, #640 `9xt9hace4k`, #639 `ybmn2f7nui`, #638 `woosw9fejd`, all Active, no new app2 row (control room, 29 December 2026); #633 `8zk4y5vfgq`, #634 `l499klkv6q`, #636 `f3foecsy5w`, #637 `9ku8bctyez`, #631 `gcntj6nbfr`, #635 `h4k25azwy3`, #632 `7nhtvfcgm7`, #630 `t2k60a6ieq`, no app2 row (control room, 29 December 2026); #625 `ios2z4q16d`, #629 `mv7x08hcyj`, #626 `740s206518`, #627 `v8ex2v6y2m` and #628 `snhti0y6gp`, all Active, no new app2 row (control room); the rows for #659, #662, #663, #665 and this docs PR are to be confirmed by the control room. #613–#624 each created an `aidjobs-frontend` production row with its squash SHA and no `aidjobs-frontend-2` row (control room, 27 December 2026; #624 = `5ic473su8l`, Active). Earlier: the #612 squash merge (docs-only) created `aidjobs-frontend` `hvrit098mi` (source `2b3c5d9`) and no app2 row; the #611 squash merge (docs-only, 2026-12-26T08:20:29Z, 13:50 IST) created `aidjobs-frontend` `ks8g2b56cv` (source `37e3bb9`, 36 s), Active, serves www, and **no** row on `aidjobs-frontend-2` (still `e8jhzwitd5`) — app2 deploy-on-push off is proven. Earlier: the #609 squash merge (2026-12-25T19:44:37Z, 26 Dec 01:14 IST) created production rows on both apps from Git with no console click — `aidjobs-frontend` `zhly91w15e`, spare `aidjobs-frontend-2` `a3c6r81si0`. The #610 squash merge (docs-only, 2026-12-26T07:22:04Z, 12:52 IST) did the same — `aidjobs-frontend` `1w2y39viow` (12:52:55–12:53:21 IST), Active, serves www; `aidjobs-frontend-2` `e8jhzwitd5` (12:52:39–12:52:47 IST). **App2 deploy-on-push off (26 December 2026, 13:24 IST, owner-approved):** `aws amplifygen3 env edit --app aidjobs-frontend-2 --env production --deploy-on-push disable` run with the local AWS CLI (CloudShell was blocked by account verification); app2 now `["main"]` / no trigger, `aidjobs-frontend` unchanged (`["main"]` / `["PUSH"]`); re-enable with `--deploy-on-push enable` only if the owner names it. App2 stays a spare: Git connected, tracks `main`, serves `e8jhzwitd5`, no domain, noindex. Only `aidjobs-frontend` auto-deploys on merge now. AWS CLI details (path, `aws login` profile): `current-state.md`; the root session was signed out by the control room on 26 December 2026 (`aws logout --profile aidjobs-amplify-preview`; `get-caller-identity` then failed with "Unable to load a existing login session"). #605, #606, #607 and #608 (after the 25 December reconnect, Result B) created no row; app2 was created 25 Dec 22:51 IST by console Create-and-Deploy (setup row `iy4aswnkgp`, not a push proof); no `main` push between app2 creation and #609. Cause unproved (app2 creation refreshing the shared Git connection, or AWS recovering the push path); aws-amplifygen3/amplifygen3#162 still open with no AWS reply. GitHub commit statuses stay empty on successful deploys; proof is the Amplify production row with the merged SHA. App2: same repo, PR previews off, no database, no custom domain; DNS stays only on `aidjobs-frontend`; both `*.amplify.app` hosts send noindex and canonical www. Amplify Gen 3 has no pause and no path skip: every `main` merge (docs, backend, website) rebuilds `aidjobs-frontend`; 21 December skip-by-path goal stays open; do not use skip markers (they also skip GitHub CI). Rejected (recorded in `current-state.md`): pausing/disconnecting app2 to test the cause, another reconnect, GitHub App reinstall, GitHub Actions deploy workflow, CLI/zip deploy, Business Support+ trial, Vercel fallback, region move. Vercel Git is disconnected; the Vercel project stays as the fallback until the owner decides to remove it. Catalogue rebuild Done (N=385 / M=58; hubs live). T1-02 Phase B; D-11 snapshots on. Brand: hiring and talent platform. **Short current state:** `current-state.md`. **Calendar:** `debt-register.md` (**20 Dec obligation closed:** server temp deletes Done 20 Dec, owner-approved; **first scheduled weekly backup confirmed 27 Dec** — task result 0, `aidjobs-aws-20261227-100001.dump` 10,052,661 bytes with jobs and sources, S3 upload 10:01:53 IST, age check OK; the 20 Dec scheduled run had failed on a busy port 15432). **Close-out follow-ups** collected during the waves: `debt-register.md`. **Done:** P-1 scale test harness (#663); end-date removal (#662); Auto switch; C-8 cadence by new jobs (#659); DOC-3 (#664) — results in "31 December 2026 (night)" below; C-7 daily task (#660) — results in `ledger-archive/closeout-2026-12-30.md`; docs catch-up (#661); X-7 cleanup (#657); R-3 promote (#649); C-6 scheduler (#656); D-7 re-check repair (#653); daily mail split (#654); docs catch-up (#658) — results in "Merges 30 December 2026 (morning)" in `ledger-archive/closeout-2026-12-30.md`; S-5 crawler cutover (#644) and docs catch-up (#655) — results in "S-5 crawler cutover (30 December 2026)" in `ledger-archive/closeout-2026-12-30.md`; description loop fixed (#652); X-8 dead crawler hooks and `metrics.py` removed (#650); R-4 sitemap ranges and R-2 follow-ups (#647); CI test fix (#651); docs catch-up (#646) — results in "Merges 29 December 2026 (evening)" in `ledger-archive/closeout-2026-12-27-29.md`; X-6 unreferenced scripts, notes and packages removed (#645); R-3 change-only rebuild code with its migration held (#643) — results in "Merges 29 December 2026 (morning)" in `ledger-archive/closeout-2026-12-27-29.md`; X-5 unused website pieces (#638); X-4 dormant extractor part 1 (#639); S-4 crawl worker program (#640); R-2 targeted revalidation (#642); R-1 catalogue fingerprint (#641) — all 29 Dec, results in "Merges 29 December 2026 (night)" in `ledger-archive/closeout-2026-12-27-29.md`; DOC-2 (#630); C-5 quieter reject logging, raw HTML only when the listing changed (#632); S-6 Google delete notices capped and expiring (#635); X-3 old enrichment deleted (#631); C-4 fewer detail downloads for saved Oracle / Cornerstone / Greenhouse jobs (#637); S-3 process role and signals, running as role `all` (#636); C-3 promote, trigger narrowed on production (#634); S-2 promote, three tables created, scheduler lease live (#633) — all 28 Dec, results in "Merges 28 December 2026 (night and morning)" in `ledger-archive/closeout-2026-12-27-29.md`; S-2 held tables, lease guard, Google file lock (#628); C-3 bulk read and one sightings write, trigger held (#627); C-1 promote, index built and verified (#626); X-2 Meilisearch part 1 with T8-11 and T3-04 part 1 (#629); W1 edge cache (#625; frontend only); S-1 (#624); C-1 held index (#623); Q-6 (#621); X-1 (#622); C-2 (#620); Q-4 after INV-1 (#619); T-1 (#618); Q-3 (#615); Q-1 (#616); Q-5 (#617); Q-2 (#614); DOC-1 (#613); first scheduled weekly backup confirmed (27 Dec); tech-debt close-out plan approved by the owner (26 Dec; `td-closeout-plan-2026-12-26.md`); Step 1 live server measure (26 Dec, read-only — keep the 2 GB server; T6-05 12h/48h leftover closed, replaced by the Amplify cache check; catalogue revalidate hook found, 361 of 362 calls 200; T6-18 Greenhouse / Workday-480 / 40-page rows not a problem; live faults: daily crawl-health mail 403 every day since at least 19 Dec, paused-source retry `uuid = text` every loop, 138 website 429s); docs catch-up after #611 + 20 Dec backup inventory (#612; Amplify `hvrit098mi`, no app2 row); docs catch-up after #610, app2 no-row proof (#611); app2 deploy-on-push off (26 Dec, local AWS CLI); docs catch-up, second auto-deploy (#610); Amplify Git proof / auto-deploy restored (#609); post-reconnect proof, Result B (#608); comment-only trigger (#607); docs catch-up (#606); docs catch-up (#605); T6-26 (#604); T6-23 (#602); T2-08 PR2 (#600); docs catch-up (#599); T2-08 PR1 (#596); T8-03 / T6-08 (#595); T6-05 ISR follow-up (#598). **Now:** the **tech-debt close-out plan** (owner approved 26 December 2026; `td-closeout-plan-2026-12-26.md`) is in execution. Waves 0 and 1 are done (DOC-1, INV-1, Q-1 to Q-5, T-1, plus Q-6); Wave 2 so far: C-2, X-1, S-1, C-1 (held index), W1, X-2, C-1 promote, C-3 and S-2 merged on 27 December (afternoon results in the "Merges 27 December 2026 (afternoon)" section in `ledger-archive/closeout-2026-12-27-29.md`); the evening PRs all merged on 28 December between 03:09 and 11:13 IST under the owner's approval of 28 December 2026 (Part 1 merge order, rebase rule (a) to (d), after-merge checks): S-2 promote #633, C-3 promote #634, S-3 #636, C-4 #637, X-3 #631, S-6 #635, C-5 #632 (results in the "Merges 28 December 2026 (night and morning)" section in `ledger-archive/closeout-2026-12-27-29.md`). Under the owner's approval of 29 December 2026, R-1 #641, R-2 #642, S-4 #640, X-4 #639 and X-5 #638 merged between 00:29 and 01:16 IST (results in "Merges 29 December 2026 (night)" in `ledger-archive/closeout-2026-12-27-29.md`). Under the second owner approval of 29 December 2026, R-3 #643 and X-6 #645 merged at 06:01 and 06:16 IST (results in "Merges 29 December 2026 (morning)" in `ledger-archive/closeout-2026-12-27-29.md`). C-1, S-2, C-3 and R-3 are applied on production (`r3_jobs_content_digest.sql` is applied on production (#649, 30 December 2026; no backfill)). On the evening of 29 December, docs #646, the CI test fix #651, R-4 #647, X-8 #650 and the description-loop fix #652 merged between 17:09 and 22:09 IST (results in "Merges 29 December 2026 (evening)" in `ledger-archive/closeout-2026-12-27-29.md`). C-5 and S-6 live checks are closed; C-4 stays open until after Project Hope's 31 December crawl. Night 30 December 2026: docs catch-up #655 `a69f9260` (01:21 IST) and the S-5 crawler cutover #644 `81aa3ca1` (01:38 IST; owner approval of 30 December 2026 for the merge and the cutover). Morning 30 December 2026, under the second owner approval of that day: #654, #653, #656, #649 and #657 merged between 03:49 and 06:46 IST (results in "Merges 30 December 2026 (morning)" in `ledger-archive/closeout-2026-12-30.md`). Docs catch-up #661 `a924a7f8` merged at 11:19:50 IST. The signed-in admin checks for S-5 and X-7 passed about 18:45 IST. Evening 30 December 2026 (owner approval of that evening): C-7 daily task #660 `72ca124c` (20:50:59 IST, 15:20:59 UTC). The C-7 next-day checks and the United Nations RSS check passed on 31 December 2026 ("31 December 2026 (day)" below). Night 31 December 2026 (owner approval of that day): DOC-3 #664 `f9007bad` (01:22:20 IST, 30 December 19:52:20 UTC), C-8 #659 `cabbd4f1` (02:18:34 IST, 30 December 20:48:34 UTC), the Auto switch, the end-date removal #662 and the P-1 harness #663. **Owner decision, 30 December 2026:** C-8's cadence by new jobs replaces the adaptive rules of decision 13 (W-39). **Owner decisions, 30 December 2026:** an employer HTTP 410 is `hard_404` in the D-7 probe classifier (D-9 unchanged), and a final URL whose path is `/vacancies/vacancy-not-found.aspx` (British Red Cross) is `hard_404`. **C-6 order:** due sources are picked by `next_run_at NULLS FIRST`, then `id`, at most 20 a round. **Owner decision, 29 December 2026:** remove the "Run due sources" button and its frontend proxy in S-5, because the backend refuses `run_due` in role `web`; X-7 #657 removed the backend route. **Owner decisions, evening of 30 December 2026** (`job-freshness-decisions-2026-12-30.md`): every source with jobs is crawled at least every 3 days, a custom interval is capped at 3 days while the source has jobs, jobs hidden by D-7 count as jobs, and the 29 active custom 7-day sources move to Auto (the write ran on 31 December 2026); one per-job rule replaces D-7's unread-source hiding and 60-day re-check (target live before 27 January 2027; the contract section 6 amendment was approved on 31 December 2026; today's D-7 rules stay until switch-on); undated jobs are never removed for age alone and are sorted newest first; undated jobs show no "Open until" date and send no `validThrough`; look for the three iCIMS sources' current careers addresses now (found: none has moved; iCIMS is offline after a security incident). The remaining false updates and the crawl-health findings of 29 December are in `ledger-archive/closeout-2026-12-27-29.md`. **Owner decisions, 31 December 2026** (same file; plan `per-job-check-trial-2026-12-30.md`): keep the 2 GB server and, before the catalogue reaches 10,000 jobs, make the remaining whole-catalogue steps of the pass incremental, confirm with the harness and run the R-3 backfill in that same step (neither built now); the per-job plan's section 7.1 recommendations and six section 10 decisions are accepted, including can't tell from the third such day on refusing or tightly capped hosts, 7, 14 and 30 days stay, and the UN Careers and BambooHR exploratory endpoints are not used; build now, with the migration and the start of the report-only week by 4 January 2027, switch-on about 13 January, the 15 January checkpoint and D-7 kept if it slips; the three iCIMS sources stay unchanged with automatic retries, the standing daily recovery approval is declined, from 6 January each execution run checks their DNS read-only and the control room proposes recovery if iCIMS is back and a source is still paused, an iCIMS check is validated after its return, and iCIMS blocks nothing; the search order, lasting pause and city flip may be built during the report-only week after the per-job build PRs have merged. The contract amendment #665 `1d118a22` merged at 02:54:24 IST on 31 December 2026. This docs PR records that merge, the open per-job pull requests, C-8 step 3 and the live checks; on merge confirm the `aidjobs-frontend` row with the squash SHA and no app2 row. **Then next:** the merge queue of 31 December 2026 in plan section 6, one at a time — the five stacked per-job build PRs (#666 to #670, open, not for merge without a separate approval naming each head) by 4 January 2027 (each merge needs its own approval; the promote needs production approval after a backup); the report-only week from the promote, during which, once the build PRs have merged, the search order, lasting pause and city flip may be built, and any not built then keep their place before lane F; switch-on about 13 January with its own approval; the 15 January checkpoint (D-7 stays if it slips); the lane F splits with P-2 once C-8 has settled; DOC-4; organisation and EIN creation and T2-18; the employer wave; T2-19 and T8-06 before beta. iCIMS follows its return and blocks nothing. The incremental pass and the R-3 backfill of `jobs.content_digest` (own approval) are one step triggered by catalogue size, before 10,000 jobs. Alongside: any further host delete (only `/tmp/hz.json` is a candidate; the PgBouncer rollback `.env` backup stays) needs a separate approval naming exact paths. **Parked unless the owner names them:** T1-01; T1-03 throwaway prove; T2-09 D-18 visible Remote/Hybrid UI; Vercel project removal; app2 deletion; IAM permissions for the CLI profile. No crawl / reindex / mass-close / EIN re-apply / host deletes unless asked.

#### Close-out results 27–30 December 2026 (archived)

The merge results, live checks, remaining false updates, city measurement and crawl-health findings of 27–29 December are in `ledger-archive/closeout-2026-12-27-29.md`. The S-5 cutover and the morning merges of 30 December are in `ledger-archive/closeout-2026-12-30.md`. Their open items are in `debt-register.md`.

#### Close-out results 30 December 2026 (archived)

The open pull requests of that morning and the evening record, including the C-7 merge, are in `ledger-archive/closeout-2026-12-30.md`. Their later results are in "31 December 2026 (night)" and "31 December 2026 (day)" below.

#### 31 December 2026 (night)

Owner approval of 31 December 2026: merge #659, run the Auto switch (separate production approval), then merge #662 and #663, one at a time, with the runbook's immediate undo approved if needed. Each was squash-merged with `--match-head-commit` after checking the gh account was AidJobs; no rebase was needed. After each merge `main` CI was green, healthz and `/api/db/status` were ok, and the merged worktree and branch were removed. The undo was not needed.

- **#664 (DOC-3):** merged as `f9007bad` at 01:22:20 IST (30 December 19:52:20 UTC). Amplify rows (control room, 31 December 2026), both succeeded: #660 `e8rq04hg9t`, #664 `tpb29l60x9` Active; no new app2 row (still `e8jhzwitd5`).
- **C-8 #659 merged.** Head `85fe3f10`, squash `cabbd4f1` at 02:18:34 IST (30 December 20:48:34 UTC). `main` CI green including the PostgreSQL step; Deploy Lightsail success; healthz `cabbd4f1`. Website started 20:48:53, crawler 20:49:00 UTC and holds the lease. Startup daily pass all counts 0; startup pass 2,386 open jobs in 1.2 s, hook 200. Journal to 20:59:01 UTC: website 103 lines, crawler 26, 0 tracebacks, no errors or warnings, 0 restarts, 77 answers 200. Step 2 passed: no `Could not read the cadence inputs` and no `Error finishing crawl` (no source was due in that window). Step 4 passed with the read-only guard: GiveWell shows "By new jobs (first 3 days: every 1 day, default)" and Mozilla Foundation, before the switch, "Every 3 days with jobs, otherwise every 7 days (custom)", both with the new note. Step 3 passed on 31 December 2026 ("31 December 2026 (day)" below). Step 5 is due after 4 January 2027.
- **Auto switch applied** at about 02:30 IST (30 December 21:00:30 UTC). The SQL from the appendix at `f9007bad` matched SHA-256 `6ab5145d…`. Before-image of the 29 rows (read-only, 20:59:32 UTC): `C:\Users\DELL\aidjobs-backups\sources-before-auto-switch-20261231-022930.json`; the owner accepted it with the 27 December weekly dump `aidjobs-aws-20261227-100001.dump` in place of a fresh dump. Dry run changed 29 and rolled back; one apply as `aidjobs_app` committed 29. Read back at 21:00:58 UTC: all 29 at 3, no source left at 7, and `next_run_at`, `updated_at` and the other recorded columns unchanged. After a reload, Mozilla Foundation's admin page shows the Auto schedule. The undo SQL in the appendix needs the owner's approval.
- **End-date removal #662 merged.** Head `15dc018f`, squash `ce69d7f0` at 02:32:18 IST (21:02:18 UTC). No backend deploy. Steps 2–5 passed at 21:03:54 UTC: an undated job shows "No deadline listed" and a rolling job "Rolling · Open until filled", each with its Posted date, `datePosted` and no `validThrough`; a job closing 31 January 2027 still shows "Closes Sun 31 Jan 2027" and `validThrough` `2027-01-31T23:59:59`; a closed undated job (`lifecycle` `closed`) shows "Closed" with no date and no JobPosting markup. The Deadline filter path was also followed in the browser.
- **P-1 #663 merged.** Head `433472f2`, squash `d59d4322` at 02:36:24 IST (21:06:24 UTC). An independent review of the fix commit `81784ffc..433472f2` gave PASS WITH NITS: 22 self-checks passed, the guards held in a smoke run, and four minor points remain (single-probe speed correction for separate warm restarts, the abrupt 15% correction threshold, probe time left in unused cold-restart fields, two report labels). No backend deploy ran; healthz stayed `cabbd4f1` and both units kept their PIDs.
- Amplify rows for #659, #662, #663 and this PR are to be confirmed by the control room.

- **Owner decisions, 31 December 2026** (full text in `job-freshness-decisions-2026-12-30.md` and `decisions.md`; revised order in `td-closeout-plan-2026-12-26.md` section 6; dates in `debt-register.md`):
  1. P-1: keep the 2 GB server. Before 10,000 jobs, make the remaining whole-catalogue steps of the pass incremental, confirm with the harness and do the R-3 backfill in that step. Neither is built now.
  2. Per-job rule: the section 7.1 recommendations and all six section 10 decisions of `per-job-check-trial-2026-12-30.md` are accepted, including can't tell from the third such day on refusing or tightly capped hosts. 7, 14 and 30 days stay. The UN Careers and BambooHR exploratory endpoints are not used.
  3. Schedule: build now; migration and start of the report-only week by 4 January 2027; switch-on about 13 January. The 15 January checkpoint and keeping D-7 if it slips stay.
  4. iCIMS: the three sources stay unchanged with automatic retries; the standing daily recovery approval is declined. From 6 January each execution run checks their DNS read-only, and the control room proposes recovery if iCIMS is back and a source is still paused. An iCIMS check is validated after its return. Later work is not blocked.
  5. Order: the search order, lasting pause and city flip may be built during the report-only week, after the per-job build PRs have merged. Lane F onward is unchanged.

- **Contract amendment #665 merged.** The owner's separate written decision under contract section 6. Sections 7.2–7.4 of `per-job-check-trial-2026-12-30.md` applied word for word with the date 31 December 2026: the per-job confirmation rule in §6, D-7 marked superseded on switch-on, and related lines in §6, §8 and §12. The two search-order edits of its section 9 applied in §2 and §6. In §9, the words " and Church World Service's" were removed from "(`/recruiting/{tenant}/{site}`; for example WFP's and Church World Service's)". Related records (its section 7.5) and `public-ux-direction.md` updated. The plan was marked approved and the decisions, the revised order and dates, #664, the Amplify rows and these results were recorded. D-7 stays in force until switch-on. Squash `1d118a22` at 02:54:24 IST (30 December 21:24:24 UTC). Docs only; healthz stayed `cabbd4f1`. `main` CI (Docs ledger and Secrets) green. The Amplify row is to be confirmed by the control room.
- **Per-job build approved** with the changes listed in section 8 of that file: five stacked PRs, the still-hidden count fix in build PR 4, code constant `report`, no allowance set. Built after #665 merged. Each merge needs its own approval.

#### 31 December 2026 (day)

Docs catch-up. The five build pull requests are open and were not merged. Merge order, each on the branch below: #666 then #667 then #668 then #669 then #670.

- **C-8 step 3 passed** (read-only, 31 December 2026). 34 active sources had been crawled since the deploy at 20:49:00 UTC on 30 December. None had a missing `next_run_at` or an interval outside the bounds, with one minute of tolerance: automatic sources with jobs between 6 hours and 3 days, automatic sources without jobs at most 14 days, and custom sources with jobs at most 3 days.
- **United Nations RSS passed.** The crawl due 30 December 23:25:58 UTC started at 23:25:59 UTC, found 453 jobs, inserted 34 and updated 4, with 0 failed saves and no `ImportError`. Status `warn` because the feed has no catalogue total. A later crawl at 05:26:11 UTC on 31 December found 402.
- **C-7 next-day steps 3 and 4 passed.** At 00:01:00 UTC on 31 December the crawler logged `Daily pass for 2026-12-31: 75 expired by deadline, 0 shelf-life, 0 unread-suppressed, 0 descriptions dropped, 0 left for the next round`, then `[crawl_health] 2026-12-31 UTC: sent; http_status=200`. The stored claim is `sent`, HTTP 200, at 00:01:00.724064 UTC.
- **Still pending:** C-8 step 5 after 4 January 2027. C-4 after Project Hope's crawl, due 31 December 22:25:52 UTC; the last crawl was 28 December 04:03 UTC and no crawl had run when this was read. Amplify rows for #659, #662, #663, #665 and this PR.
- **Read-only preview of the per-job rule** at 07:10:08 UTC, before the migration (`has_column` false): 99 jobs due, of which 60 hidden; the outage gate passed. 2,370 open jobs, 93 to fetch. No outbound fetch was made.

Open, not merged:

| PR | Head | Base | Review |
| --- | --- | --- | --- |
| #666 classifier and fetch plans | `61925036` | `main` | PASS WITH NITS, then re-review PASS WITH NITS |
| #667 daily run, modes and held migration | `c2054c5c` | `pjc/1-classifier` | PASS WITH NITS, then re-review PASS WITH NITS |
| #668 crawl restore and observation | `65a72133` | `pjc/2-run` | FAIL, then re-review PASS WITH NITS |
| #669 catalogue, mail, D-3 and the still-hidden count | `0555a034` | `pjc/3-restore` | FAIL, then re-review PASS WITH NITS |
| #670 promote the migration | `45bc64a4` | `pjc/4-catalogue-mail` | PASS WITH NITS. Needs a separate production-apply approval. Git blob `61060ab028f2e90dba0b20de00e037cf95936d09` |

Replay of 182 saved trial pages matched the trial except the World Vision Australia job that 8.3 says stays open. `docs/runbooks/schema-migrations.md` and `schema-baseline.md` still describe 9 active migrations; update them after #670 merges.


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
| 31 Dec 2026 | Contract amendment for the per-job confirmation rule and the search order | `1d118a22` #665 |
| 31 Dec 2026 | P-1 local scale test harness | `d59d4322` #663 |
| 31 Dec 2026 | End-date removal: no "Open until" date or `validThrough` for undated jobs (frontend only) | `ce69d7f0` #662 |
| 31 Dec 2026 | C-8 crawl interval from each source's rate of new jobs; 3-day cap | `cabbd4f1` #659 |
| 31 Dec 2026 | DOC-3 job freshness decisions, C-7 merge and new order | `f9007bad` #664 |
| 30 Dec 2026 | C-7 daily pass, paused retry and mail in their own timed task | `72ca124c` #660 |
| 30 Dec 2026 | Docs catch-up for the 30 December morning merges | `a924a7f8` #661 |
| 30 Dec 2026 | X-7 24 unused routes, Meilisearch leftovers and legacy SQL search removed | `1b85f9ac` #657 |
| 30 Dec 2026 | R-3 promote: `jobs.content_digest` applied; change-only rebuild live; no backfill | `e7ef249f` #649 |
| 30 Dec 2026 | C-6 due sources in SQL; scheduler wakes at the next due time | `1c45e32f` #656 |
| 30 Dec 2026 | D-7 re-check probes repaired; HTTP 410 and vacancy-not-found are `hard_404` | `d221f7f5` #653 |
| 30 Dec 2026 | Daily crawl-health mail split into new, ongoing and paused issues | `bc74212b` #654 |
| 30 Dec 2026 | Docs catch-up for the S-5 cutover | `3455b923` #658 |
| 30 Dec 2026 | S-5 crawler cutover: `aidjobs-crawler` runs the crawler; the website is role `web` | `81aa3ca1` #644 |
| 30 Dec 2026 | Docs catch-up for the 29 December evening merges | `a69f9260` #655 |
| 29 Dec 2026 | Description loop: cleared descriptions of expired jobs are no longer refilled | `ad9917ff` #652 |
| 29 Dec 2026 | X-8 dead crawler hooks, `metrics.py` and `prometheus-client` removed | `101deb9d` #650 |
| 29 Dec 2026 | R-4 sitemap children fetch their own range; R-2 follow-ups | `019405b0` #647 |
| 29 Dec 2026 | CI test fix: pinned clocks and a clean lease helper stop | `fefd9f38` #651 |
| 29 Dec 2026 | Docs catch-up for the 29 December merges | `b2b1ece5` #646 |
| 29 Dec 2026 | X-6 97 unreferenced scripts, notes and packages removed | `01ce53d6` #645 |
| 29 Dec 2026 | R-3 change-only catalogue rebuild code; `r3_jobs_content_digest.sql` held (applied by #649, 30 Dec) | `21d6f638` #643 |
| 29 Dec 2026 | X-5 unused website pieces, `packages/` and the Backfill button removed (frontend only) | `414cdabb` #638 |
| 29 Dec 2026 | X-4 dormant extractor part 1 (18 files deleted) | `35f37e73` #639 |
| 29 Dec 2026 | S-4 crawl worker program (not started in production) | `4dbff140` #640 |
| 29 Dec 2026 | R-2 revalidate only the changed landings, home and sitemaps | `7e86a81b` #642 |
| 29 Dec 2026 | R-1 catalogue fingerprint; unchanged passes skip the swap and hook | `ac7e7dc5` #641 |
| 28 Dec 2026 | DOC-2 wave catch-up | `b67578a2` #630 |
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
| R-3 `jobs.content_digest` backfill | Moved 31 Dec 2026 to the incremental-pass step before 10,000 jobs; own approval | `infra/migrations/held/README.md`; `debt-register.md` |
| T1-02 hosted-recovery drill (throwaway resource) | Needs own approve before any resource | `technical-debt-plan.md` T1-02 |
| Parked product notes (ReliefWeb path when asked; shareable landing URLs; USA brand-fit; desktop search placement; home/landing wording apply) | Record only until each is picked up | `brand-positioning.md`; UX-25; coverage-unlock Pillar B |
| Apply-link Layer B schedule / soft-404→expiry | Taken up by the per-job rule for unconfirmed jobs only (30 Dec 2026; contract amended 31 Dec 2026); otherwise parked, own approve each | contract §6; `job-freshness-decisions-2026-12-30.md` decision 2; apply-link plans |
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

Historical narrative (tip preamble, legacy current state, full Done, open-work W essays, growth/employer streams, pre-2026-11 Archive, close-out results of 27–29 December 2026 in `ledger-archive/closeout-2026-12-27-29.md` and of 30 December 2026 in `ledger-archive/closeout-2026-12-30.md`): **`docs/architecture/ledger-archive/`** — see `ledger-archive/README.md`. Do not treat it as the first read.
