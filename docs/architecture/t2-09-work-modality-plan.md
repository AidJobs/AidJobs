# T2-09 — Work modality field + detection rules (D-18 prep)

**Date:** 19 December 2026  
**Scope:** Investigate + plan only. **No build in this chat.** No production crawl / reindex / EIN / DB writes. No host deletes. No throwaway Lightsail.  
**Live tip at investigate:** `ce8f0019` (PR #579 T2-06).  
**Debt row:** `technical-debt-plan.md` T2-09 / decision **D-18**. Cited: `remote_modality.py`, `title_facts.py`, `search.py:846`; DM-09 (hand read of 28 jobs). Action: separate work-arrangement field; strict detection; hand-label ~200 US open jobs and score first; then Remote filter/badge = fully remote only and hybrid its own label (**D-18**, visible). Google-markup hybrid-as-remote is **already fixed** (W-59, PR #524).  
**Agent:** C (this plan). Public Remote filter/badge UX is a **later** chat/PR after the labelled score passes — **not** in the build slice this plan authorises.

---

## 0. Decision reminder (already made)

**D-18 (TD plan §1.4 / decisions index, 15 December 2026):** The Remote filter and badge show **only fully remote** jobs; **hybrid is its own label**. That is a **visible** change, built **after** a hand-labelled test of about 200 US jobs (T2-09).

**Split ownership (debt plan chat map):**

| Slice | Owner | When |
|---|---|---|
| Field + detection rules + ~200 US hand-label score | Data-correctness / Agent C (this plan’s build) | **This approve-build** |
| Public Remote filter + badge + Work-style facet labels (D-18 visible) | Public-site chat | **Later PR**, only after labelled score passes |

**This plan’s authorised build slice:** score / detection rules (+ write `work_modality` as needed, migration only if a new column is required) **first**. Explicitly **do not** change public Remote filter/badge UX in that slice.

---

## 1. Current state (verified at tip `ce8f0019`)

### 1.1 Live paths vs debt-plan cites

| Debt cite | Live at tip | Role |
|---|---|---|
| `contracts/remote_modality.py` | **Correct path.** Central Package R detector: kinds `home_based` \| `remote` \| `hybrid`; OR-sets `is_remote=True`; never clears True→False; strips hardship “remote area”, benefits boilerplate, and some negations. | Persist + facts chips |
| `title_facts.py` | **Correct.** `facts_of` sets `remote` / `modality` via `remote_from_texts` / `modality_from_texts`; `is_remote is True` forces `remote=True` and default chip `"Remote"` if modality empty. | Search / catalogue facts |
| `search.py:846` | **Still present.** Legacy SQL filter: `work_modality = 'remote' OR work_modality = 'hybrid'` when `is_remote` filter is true. Public discovery today uses the **in-memory index**, not this path for the Work facet. | Stale coupling: column empty, filter still OR hybrid |
| W-59 / Google markup | **Done.** `apps/frontend/lib/site/jobPostingJsonLd.ts` `isConfirmedFullyRemote` — TELECOMMUTE only when facts modality is exactly `remote`, title/place says Remote **or** explicit fully/100% remote, and no hybrid/office/negation signs. PR #524 (`fff2a027`). | Markup only; **does not** fix site filter/badge |

Canonical modules for this debt:

- Detector: `apps/backend/contracts/remote_modality.py`
- Persist hook: `apps/backend/contracts/persist.py` (`apply_remote_modality`)
- Upsert compared fields: `apps/backend/contracts/upsert.py` (`is_remote` in `VALIDATED_FIELDS`; **`work_modality` not written**)
- Title facts: `apps/backend/app/title_facts.py`
- Public discovery facet: `apps/backend/app/public_search_index.py` (`is_remote_modality`, facet `work` → `"Remote"`)
- Public UI bucket: `apps/frontend/lib/site/jobs.ts` (`isRemoteModality`, `WORK_STYLE_REMOTE_LABEL = 'Remote / home-based / hybrid'`); `PublicSite.tsx` Work facet
- Structured data (done): `apps/frontend/lib/site/jobPostingJsonLd.ts`
- Prior OR-true backfill: `apps/backend/scripts/backfill_remote_modality.py` (sets `is_remote` only)

### 1.2 Schema — `work_modality` exists; never written

- Column `jobs.work_modality text` is in `infra/schema_baseline.sql` (~468) and `scripts/run_migration.py` / `check_missing_columns.py`.
- TD-00 measure: **empty on every open job** (still the design gap: no writer).
- Persist / upsert / Package R backfill touch **`is_remote` only**. No code path assigns `work_modality`.
- Public job API already **selects** `work_modality` (`app/public_job.py`); frontend loads it as nullable text (`loadPublicJob.ts`) — unused for the Work facet today.

**Recommendation:** **reuse** `jobs.work_modality` (no new column unless a CHECK/enum or provenance companion is justified). Prefer a **companion** only if we need score provenance without overloading text (`work_modality_basis` later — **out of first build** unless scoring needs it). First build: write canonical lowercase tokens into existing `work_modality`.

### 1.3 `is_remote` is one collapsed bucket

By design (`remote_modality.py` docstring + `apply_remote_modality`):

- `is_remote=True` when **any** of home-based, remote, or hybrid is detected.
- Never writes `False` (OR-true; silent recrawl does not clear).
- Chip labels can join kinds: e.g. `"Remote / Hybrid"` (`modality_chip_label`).

Public surfaces treat that bucket as “Remote”:

| Surface | Behaviour today |
|---|---|
| Work facet / filter | `isRemoteModality` → facet value `"Remote"`; label `Remote / home-based / hybrid` |
| List/detail chip | `workModalityLabel` → facts modality or `"Remote"` |
| Discovery mention `@work:Remote` | Same `is_remote_modality` |
| Legacy `search.py` SQL | `work_modality IN (remote, hybrid)` if that path is used |
| Google JobPosting | **Strict** fully-remote only (W-59) — already diverged from the site filter |

Measured TD-00 (open US, n=757, read-only): `is_remote` true 333 / null 335 / false 89; among the 333, many hybrid-only or hybrid+remote; title+location-only confident fully-remote ~68–102. Description-only flags are unreliable.

### 1.4 Detector gaps vs D-18 / debt text

Package R already handles many negations and hardship senses (`test_remote_modality.py`). Remaining gaps that matter for a **fully-remote** label:

| Gap | Evidence |
|---|---|
| Negation phrasing still slips through | Debt DM-09: “does not offer **fully remote positions**” / “does not **involve** remote or hybrid”. Backend `_NEGATED_REMOTE` requires `remote work(ing)?` after offer/allow…; **`involve` is absent**; **`positions`/`roles` after “fully remote”** may not strip. Frontend W-59 regex set is stricter (includes `involve`, broader “not … remote”). |
| `"X or Remote"` / choice titles | Debt action: treat as **not** fully remote. Neither Python detector nor (as a dedicated rule) the site filter encodes this; W-59 place/title Remote match would still fire on `"NYC or Remote"` unless hybrid/office signs appear. |
| Hybrid counted as Remote on site | By design of `is_remote` + Work facet — **D-18 target**, not a bug in markup. |
| `work_modality` unused | Search normalizer knows remote/hybrid/onsite/WFH (`test_search_params.py`) but writers never populate. |
| ATS feeds set `is_remote=True` loosely | `crawler_v2/ats_feeds.py` several True assignments; persist then OR-merges via detector — can inflate the bucket without writing arrangement. |

**Do not** change W-59 markup logic in the T2-09 field build; **align** the new `work_modality='remote'` rule with `isConfirmedFullyRemote` intent (precision over recall), then share fixtures where practical.

### 1.5 What “score first” already taught (DM-09, n=28)

Indicative only (debt plan ~589):

- Title/location saying Remote is relatively reliable.
- Description-only remote flags are not.
- Hybrid group mostly OK; “hybrid and remote” group had **0** fully remote; several on-site missed by negation.
- Benefits boilerplate caused false remotes.

The ~200 US hand-label is the gate before any visible D-18 UI.

---

## 2. Recommended design

### 2.1 Canonical field values

Write **`jobs.work_modality`** as one of:

| Value | Meaning (for D-18 later) |
|---|---|
| `remote` | Fully remote / home-based / telework **as the role’s arrangement** (not hybrid, not “or Remote”) |
| `hybrid` | Hybrid / remote+office mix / days-in-office |
| `onsite` | On-site / in-office / in-person with no remote/hybrid arrangement |
| `unknown` | Ambiguous, optional/negotiable only, or insufficient signal |

**Home-based / WFH / telework:** map into **`remote`** when there is no hybrid/office-days conflict (matches D-18 “fully remote” spirit and today’s chip “Home-based” as remote-class). Do **not** invent a fifth public filter value in the first build.

**`is_remote` during this slice:** keep today’s OR-true behaviour (`remote` \| `hybrid` \| home-based kinds → True) so **public Remote filter/badge stay unchanged**. Also write `work_modality` on the same persist path. After D-18 UI: Remote filter keys off `work_modality = 'remote'` (and/or a derived facts field); hybrid facet keys off `hybrid`.

### 2.2 Detection rules (strict `remote`; separate `hybrid`)

Single module ownership remains `contracts/remote_modality.py` (extend; do not fork a second detector for persist). Add a pure function, e.g. `classify_work_modality(...) -> Literal["remote","hybrid","onsite","unknown"]`, used by persist + score script + unit tests. Chip helper can derive display from the same classification later; **this slice may keep chip strings as today** if changing chips would alter public UX — **recommend:** write DB field only; leave `modality_from_texts` chip join behaviour **unchanged** until D-18 UI PR (or gate chip changes behind the same labelled pass).

**Priority (first match wins; precision over recall for `remote`):**

1. **Negation / exclusion wins against remote**  
   Expand backend negations toward W-59’s set: `involve`; “fully remote **positions|roles|jobs**”; “not eligible for fully remote”; partial/occasional/negotiable remote; commute/relocate-required when used as anti-remote. If negation fires and no clear hybrid, prefer `onsite` or `unknown` (fixture-pin: office-required → `onsite`; vague “not remote” alone → `unknown`/`onsite` by evidence).

2. **Hybrid / office-days** → `hybrid`  
   Existing `_HYBRID`; plus office N days/week; “hybrid within …”; remote **and** office wording together.

3. **`"X or Remote"` / choice place or title** → **not** `remote`  
   Pattern family: `\b\w[\w\s,./-]{0,40}\bor\s+remote\b` / `remote\s+or\s+…` in **title or place only**. Classify as `unknown` (or `hybrid` if office/hybrid also present). Debt: not fully remote.

4. **Fully remote** → `remote` only if **all** hold:  
   - Title or place says Remote (hardship-safe), **or** body says fully / 100% / entirely / completely remote (or clear home-based/WFH/telework as role arrangement); **and**  
   - No hybrid/office/negation/`or Remote` signs in title, places, or description (same spirit as `isConfirmedFullyRemote`).

5. **On-site cues without remote/hybrid** → `onsite`  
   on-site, in-office, in-person, office-based, etc.

6. Else → `unknown`.

**ATS True flags:** do not trust ATS `is_remote` alone for `work_modality='remote'`; run the classifier on text. May still OR `is_remote` for the legacy bucket.

### 2.3 Persist / upsert / backfill

1. After `apply_remote_modality` (or fold into it): set `payload["work_modality"] = classify_...`.
2. Add `work_modality` to upsert `VALIDATED_FIELDS` (and LOAD_COLUMNS in persist) so updates compare and write.
3. **Never clear** a stored `remote`/`hybrid` to empty on silent recrawl without text — follow existing OR-true discipline for `is_remote`; for modality, **recommend overwrite from classifier when description/title/location present**, else keep stored (fixture-pin).
4. Backfill script (sibling of `backfill_remote_modality.py`): dry-run readonly first; `--apply` only with separate owner approval + jobs dump (T1-02 / usual apply gate). Updates `work_modality` (+ optionally refresh `is_remote` OR-true only). **Not** required to merge the code PR; run after merge when owner asks.
5. Title facts: optionally set `facts["work_modality"]` from classifier for catalogue — **recommend yes** for scoring/debug; keep `facts["remote"]` / chip `modality` behaviour **unchanged** in this slice so public badges do not shift.

### 2.4 Hand-label protocol (~200 US open jobs)

**Goal:** Gold labels to score the new classifier **before** any D-18 UI change.

| Item | Recommendation |
|---|---|
| Population | Open US jobs (`country_iso = 'US'` or existing US domestic cohort helper if already the open-set convention); exclude deleted/hidden |
| Sample size | **200** labelled rows (debt). Draw **220–230** to allow skips |
| Sampling | Stratified, reproducible seed: (A) ~70 with `is_remote IS TRUE`; (B) ~70 with remote/hybrid/home keywords in title\|location\|description but `is_remote` not true; (C) ~60 with no keyword; optionally oversample titles matching `or Remote`. Export CSV via readonly script (no apply) |
| Label set | Exactly: `remote` \| `hybrid` \| `onsite` \| `unknown` (same tokens as DB) |
| Who labels | **Owner (user)** is gold standard; agent prepares export + rubric + score harness. Optional second pass on disagreements only if owner asks |
| Rubric (short) | `remote` = role can be done fully away from employer site with no required office days; `hybrid` = required or expected office mix; `onsite` = must be at a workplace; `unknown` = optional/negotiable/unclear/`City or Remote` without clarity. Prefer `unknown` over guessing |
| Blindness | Label from title, org, place, and description snippet/full text **without** seeing the model’s predicted label (CSV column for gold empty) |
| Score computation | Script loads gold CSV + runs classifier on same text fields; report: accuracy; **precision & recall for `remote`** (primary D-18 gate); precision for `hybrid`; confusion matrix; list false `remote` (must be near-zero) |
| Pass bar (recommend) | **Precision(remote) ≥ 0.95** on the 200; **recall(remote) ≥ 0.70** (precision-first); **zero** false `remote` on rows gold-labelled `onsite`. If fail: tighten rules, relabel edge cases, do **not** open D-18 UI PR |
| Artifacts | Labels live outside production DB (repo `fixtures/` or owner-held CSV — **recommend** `apps/backend/fixtures/work_modality_us200.csv` only if owner consents to commit PII-light fields; otherwise keep local + hash of ids in tests). Unit fixtures (synthetic strings) always in-repo |

### 2.5 Alignment with W-59 (already done)

- Keep `isConfirmedFullyRemote` as the markup gate; do not loosen it.
- Prefer sharing test cases between Python classifier and JsonLd tests (same strings: PATH “does not offer fully remote positions”, “NYC or Remote”, hybrid metro, clean “Remote US”).
- After D-18 UI, markup and filter should agree on “fully remote”; until then markup stays stricter than the site filter (acceptable, already live).

### 2.6 Out of scope for the authorised build slice

- Public Remote filter, Work facet label, badge/chip copy, composer `@work` tokens, landing remote hubs (**D-18 UI** — later).
- Changing Google markup (W-59 done).
- Production crawl, reindex, EIN, host deletes, throwaway Lightsail.
- Rewriting `is_remote` semantics to fully-remote-only (would change UX immediately).
- Pay / T2-19, debt-register / T7-03, T2-06/T2-07 mail work.

---

## 3. Build order / PRs

Work from a new worktree on up-to-date `origin/main` after approve-build. One merge at a time.

| PR | Contents | Why this order |
|---|---|---|
| **This docs PR** | `docs/architecture/t2-09-work-modality-plan.md` only | Investigate + design; no merge of build |
| **Build PR 1 (authorised by approve phrase)** | Extend `remote_modality.py` with `classify_work_modality`; unit fixtures (negation, hybrid, `or Remote`, fully remote, onsite, unknown); persist + upsert write `work_modality`; optional facts field for debug; score script + synthetic golden tests; **do not** change `PublicSite` / `jobs.ts` Work facet / Remote badge behaviour | Field + rules + score harness first |
| **Ops (separate approval)** | Readonly sample export; owner hand-label; run score; optional `--apply` backfill of `work_modality` after dump | No silent production write |
| **Later — D-18 UI (not authorised here)** | Remote filter/badge = `work_modality === 'remote'` (or equivalent); Hybrid facet/label; update `WORK_STYLE_REMOTE_LABEL`; discovery facet; composer tokens; tests | Only after labelled score passes |

**Branch (build, when approved):** e.g. `td/t2-09-work-modality` from `origin/main`.

**Migration:** none expected if reusing `work_modality`. If a CHECK constraint or `work_modality_basis` is added, use `infra/migrations/` + T1-04/T1-05 runner with usual DDL approval — call that out in the build PR description before apply.

---

## 4. Risks

| Risk | Mitigation |
|---|---|
| Writing `work_modality` while UI still uses `is_remote` → unused column again | Intentional; document; D-18 UI is the consumer; score script proves values first |
| Tight remote rules lower recall; operators expect old bucket | Keep `is_remote` OR-true until D-18; communicate precision-first bar |
| `"or Remote"` over-rejects true remote titles | Fixture edge cases; prefer `unknown` not `onsite` |
| Negation strips too aggressively (“Office of the …”) | Port W-59 “Office of the” safe cases into Python tests |
| Backfill without dump / wrong role | Same gates as Package R backfill (`aidjobs_readonly` dry-run; `aidjobs_app` apply; pg_dump first) |
| Chat 2 starts D-18 UI before score passes | Approve phrase and §0 forbid it; control-room gates UI PR on score note in ledger |
| ATS True inflates `is_remote` still | Accept until D-18; classifier ignores ATS for `work_modality` |

Regression risk: **Low** for Build PR 1 if public UX untouched; **Medium** when D-18 UI later lands (visible change — debt rating).

---

## 5. Collision / coordination

| Item | Owner |
|---|---|
| `contracts/remote_modality.py`, persist/upsert, score/backfill scripts | **T2-09 build (this plan)** |
| `jobPostingJsonLd.ts` W-59 | **Do not regress**; share fixtures only |
| `PublicSite.tsx` / `lib/site/jobs.ts` Work facet | **D-18 UI later** — no edits in Build PR 1 |
| `search.py:846` legacy OR hybrid | Optional cleanup in D-18 UI PR (point at `work_modality = 'remote'` only) or leave dead if unused |
| T2-06 / T2-07 | No shared files with this slice |

---

## 6. Owner approval

Exact phrase to approve **this plan** (investigate + design; authorises a follow-on build chat for **Build PR 1** as in §3 — field + detection rules + hand-label score harness; **not** public Remote UX):

**Approve build T2-09 (work modality field + detection rules + ~200 US hand-label score; public Remote UX later / D-18)**

Does **not** approve: merge of a build PR, production crawl/reindex/EIN/DB writes, backfill `--apply`, public Remote filter/badge/facet changes, host deletes, or throwaway Lightsail.

---

## 7. Path of this plan file

`docs/architecture/t2-09-work-modality-plan.md`  
Worktree: `c:\Users\DELL\Documents\AidJobs App\AidJobsGit-t2-09-plan`  
Branch: `docs/t2-09-plan` @ `ce8f0019`
