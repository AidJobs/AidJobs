# AidJobs — instructions for coding agents

Before any work, read `docs/architecture/progress-ledger.md`. It records what is done, what is open, the recommended order, and how this project is run.

**Brand and public language:** `docs/architecture/brand-positioning.md` (recorded 8 December 2026). AidJobs is a hiring and talent **platform** for the nonprofit / global development ecosystem — **not** a “job board.” Prefer platform, hiring, talent, careers, opportunities, nonprofits, charities, foundations, NGOs, international development. Do not introduce “job board” as self-description in new copy; applying new wording to live UI/SEO is a separate approved step.

**Current order (tech-debt / USA-first period, from 15 December 2026):** follow `docs/architecture/technical-debt-plan.md` and the handover in `docs/architecture/progress-ledger.md`. The growth plan's section 7 order (chosen 30 October 2026, PR #67) is **on hold** for this period (decision D-1); its design rules (sections 4.1 to 4.6) still apply. **Orchestration (D-17 amendment 16 December 2026; clarified 17 December 2026):** one control-room chat owns sequencing, ledger, and starting prompts; one execution chat does the work. **Use multiple agents inside the execution chat whenever tasks can run in parallel** (different file areas or independent ops) to save time — without lowering quality gates or overlapping the same working tree unsafely. Production still one merge at a time. **Live tip `e7e6831f` (PR #563 orgs UPDATE grant + `--skip-name`).** **Done:** W-72–W-73; #548–#563 path; T2-04 `us_state` apply (653); D-7 unsuppress (539); T2-05 investigate + plan + Slice A + Gate 8 orgs **applied** (142); Slice C dry-run + **EIN `--apply`** (58 EIN; UN/Edify/Project Hope held); T1-02 Phase B; D-11 snapshots on. **Now:** T2-05 Slice D (EIN-verified cohort) + T2-13 persist `organisation_id` (one PR). **Next after merge:** catalog rebuild (ask owner). **Deferred:** T1-01, T6-06, Gate 8 FK apply. The approved design demo remains the git tag `ux-demo-approved-2026-10-21` (reference only; never merged).

The rules are in `docs/architecture/aidjobs-migration-contract.md` and `docs/architecture/crawler-completion-plan.md`. The ledger, the UX plan, and the growth plan do not override them; their amendments of 30 October 2026 are recorded in those two documents. A UX step marked "Contract decision" is not approved for implementation until the user records that decision.

Key conventions, detailed in the ledger:

- Every step needs the user's explicit approval: to investigate, the plan (which covers building it, the review and its fixes), and the merge (which names the head commit and covers deleting the merged branch). Details in the ledger.
- Start each stage in a new chat; the ledger is the handover.
- Work on a branch through a pull request. Do not push `main`. Merging to `main` publishes the frontend on Vercel and deploys the backend on the AWS Lightsail server (Render is suspended and unused; the database is AWS Lightsail PostgreSQL since 13 December 2026).
- Do not crawl production, write to the jobs database, or reindex search unless the user asks for that step.
- On admin pages, use the read-only browser guard described in the UX plan; never trigger a destructive control during verification.
- Never stage `apps/backend/scripts/diagnose_enrichment_bias.py` or `tests/test_link_heuristics.py`.
- Never print a secret or the contents of an `.env` file. To check a setting, run `node scripts/env_check.mjs NAME` (it shows only whether it is set, its length, and a URL's shape). The project's secret guard (`.cursor/hooks.json`) refuses the usual ways of printing one; do not look for another way round it.
- Update the ledger, and the UX plan for UX steps, when a step is finished.
- Be thorough up front (the user, 14 November 2026):
  - Before handing over a plan, a prompt for a new chat, or a finished step, think through every scenario and every action it needs, and put all of them in that one deliverable, in order. Never add a step after the user has acted on what was given.
  - Before writing a prompt for a new chat, check the state it will start from: the main folder and every worktree up to date with `origin/main` (checked first, so local changes are not touched), no leftover branches or temporary clones, and the ledger's records complete. Fix what can be fixed first; put the rest in the prompt as its first step.
  - Recommend; don't hand decisions back. When there is a choice, give a clear recommendation with reasons. Ask the user only for decisions that are genuinely theirs, with the recommendation alongside. When the user decided something earlier, remind them plainly what they chose and when.
  - After a merge, as part of the step and within the approval rules: fast-forward the main folder (checking first that the incoming commits don't touch local changes), delete the merged branch and any temporary clones, and confirm the local archives are intact.
