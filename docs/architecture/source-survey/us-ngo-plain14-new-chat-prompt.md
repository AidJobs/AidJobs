# New chat prompt — US NGO plain14 Phase 0 + read-only W-40 probes

Copy everything below the line into a new Agent chat.

---

You are continuing AidJobs gradual source growth (growth plan §7 step 6). Read `docs/architecture/progress-ledger.md` first, then execute the **approved** plan `docs/architecture/us-ngo-plain14-readonly-probe-plan.md` (user approved 7 December 2026: plan as written; Phase 0 + probes only).

## First steps (state) — do these before any Phase 0 request

1. `git fetch origin`. Confirm `origin/main` includes PR #376 merge (`e86df9b7` or later tip that contains US NGO discover/truth records + Package 4).
2. **Do not use the dirty main folder if it is on another WIP branch.** Create a clean worktree from `origin/main`, e.g. `AidJobsGit-us-ngo-plain14` on branch `survey/us-ngo-plain14-probe`. Leave `records/package-e-done` and other worktrees untouched.
3. Confirm local demo archives still present (`brand-logo`, `employer-demo`, `ux-demo` worktrees). Do not delete them.
4. Prune stale remote refs if `feat/us-ngo-discover-truth-onboard` still appears locally after prune.
5. Ensure the approved plan file exists on the worktree (it may be untracked on the package-e branch only). If missing from `origin/main`, copy from the main folder path `docs/architecture/us-ngo-plain14-readonly-probe-plan.md` into the worktree **or** commit it on the survey branch as the first docs commit after Phase 0 results — prefer including the approved plan + result CSVs together at the end. Do not block Phase 0 on that commit.
6. Confirm Live sources still **64** (read-only). Do not onboard.

## Then execute the plan in full, in order

Follow sections 4.2 → 4.5 of `us-ngo-plain14-readonly-probe-plan.md` exactly:

### Phase 0 (all 14)

- GET-only, User-Agent `AidJobsBot/1.0 (+mailto:aidjobz@gmail.com)`.
- Per org: robots.txt for the careers host → one GET of the truth careers URL → at most one same-site catalogue follow if clearly linked.
- ≥5 s between hosts; stop a host on challenge (do not hammer).
- Honour pre-flags: Hostage Aid (single-job URL → find parent listing or drop); IYAFP/jobzilla (aggregator → prefer employer-owned URL or drop); Handicap International (Workable `/j/` is not a board).
- Save verbatim HTML under gitignored `raw-html/` (do not commit bodies).
- Write `docs/architecture/source-survey/us-ngo-plain14-phase0.csv`.

### Phase 1 — signed-in admin probe only

- Only orgs that passed Phase 0 with a real catalogue URL (not single job, not marketing-only, not aggregator-only).
- Signed-in admin `POST /api/admin/sources/probe` / Check address only. **No** Add as pending, **No** Activate, **No** crawl, **No** job DB write.
- One timeout retry after ≥30 s then `probe_timeout`.
- Write `docs/architecture/source-survey/us-ngo-plain14-probe.csv` and `us-ngo-plain14-verdict.csv` (statuses from plan §4.4).

### Stop conditions

- After verdict CSV: recommend the ready list (`ready_html` / `ready_ats_redirect`) with exact URLs.
- **Stop.** Do not onboard. Ask the user only for onboard approve if any are ready.
- Update the plan status line to Phase 0+probe Done when results are written; add a short ledger note when committing docs (separate merge approve).

## Hard rules

- Never print secrets or `.env`; use `node scripts/env_check.mjs NAME` if needed.
- Never stage `apps/backend/scripts/diagnose_enrichment_bias.py` or `tests/test_link_heuristics.py`.
- Never push `main`. Work on a branch through a PR for docs/results only when ready; merge needs its own approve naming the head commit.
- Growth design rules §§4.1–4.6 apply; migration contract and crawler-completion-plan are not overridden.

## Cohort reminder (14)

APHRC, AMORE, Amazima, Amideast, Anudip, FSVC, Handicap International (hi-us), Heal Palestine, Hostage Aid, Innovation Africa, ICBA (biosaline), IYAFP, JA Arizona, Rahma WW — exact URLs in the plan table §2.

## Done looks like

Phase0 + probe + verdict CSVs written; clear recommend list; no sources activated; user asked for onboard approve only if something is ready.
