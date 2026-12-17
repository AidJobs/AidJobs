# T2-05 investigate — nonprofit / Gate 8 (17 December 2026)

**Status:** Investigate Done. **Plan approved 17 December 2026** (§7 + labelling amendment). **Slice A** (docs + enriched held Gate 8 + tests) may ship as a code PR. **No Gate 8 production apply. No EIN backfill apply. No cohort behaviour merge.** No jobs writes / crawl / reindex unless separately approved.

**Agent:** Execution chat Agent B  
**Purpose:** Read-only check before T2-05 build plan approval (plan approval is separate from each production apply).

**Method:** Production via SSH tunnel → `scripts/with-readonly-db.ps1` → `aidjobs_readonly`. Every session proved `transaction_read_only: on` and `role: aidjobs_readonly`. Counts and names only. Tunnel closed after queries.

**Open-job rule used:** `contracts/open_job.py` — `status = 'active' AND deleted_at IS NULL AND (deadline IS NULL OR deadline >= CURRENT_DATE)`.

---

## 1. Executive summary

1. **Gate 8 is still unapplied.** There is no `organisations` table and no `organisation_id` on `jobs` or `sources` (same gap as the 8 November 2026 W-37 schema note).
2. **Gate 8 alone does not implement D-5.** Held SQL creates org rows from trimmed `sources.org_name`, copies a single consistent `org_type` when unambiguous, and backfills FKs. It stores **no EIN, no IRS status, no match basis**.
3. **Today’s “nonprofit” signal is free-text `sources.org_type` plus name patterns.** Landings join `s.org_type AS org_type` (`landings.py` `load_open_landing_jobs`). `jobs.org_type` is **blank on every row** (0 of 5,002).
4. **Open inventory (17 Dec):** **2,387** open jobs; **793** US (`country_iso = US`); **82** distinct US employer names; **128** distinct employer names among all open jobs.
5. **Source `org_type` on open jobs:** ingo 1,348 · un 572 · foundation 232 · blank 235. On US open: ingo 610 / un 91 / foundation 62 / blank 30.
6. **US nonprofit hub (v1 pattern, via source type):** about **672** US open jobs / **77** orgs would enter the cohort when `org_type ∈ {ngo,ingo,foundation,charity}` (UN excluded). Name-pattern matches on open US jobs: **0** (hub is driven by labels, not names).
7. **Gate 8 would create about 142 organisations** (distinct trimmed source names with a non-empty name). Of those, **124** get a single type, **18** get `type` NULL (blank or conflicting). **0** case-fold near-duplicate name groups. **128** of those names currently have at least one open job.
8. **Shared ATS among open jobs (apply URL family):** greenhouse 567 / workable 285 / lever 153 / ashby 6 (plus workday, bamboo, etc.). Blank-`org_type` employers on those four ATS (names + open counts): CIMMYT 50, IITA 25, Street Child 15, Larkin Street Youth Services 12, Esalen Institute 11, METR 7, The Agency Fund 6. None of those seven names scream “Inc./LLC for-profit”; the sharper commercial-looking blanks elsewhere include **Technopolis Group** (10 open, Personio) and source **MicroSave Consulting** (active, blank type; no open jobs in this snapshot).
9. **Verified EIN count today: zero.** No `ein` / `irs_status` / `nonprofit_verified` / `tax_id` / `ein_match_basis` columns exist anywhere. After a D-5 cutover with no matches yet, the public “nonprofit” cohort would be **empty** until matching ships.
10. **Recommendation (accepted in plan approval):** treat T2-05 as **EIN-backed organisations + cohort switch**, not “promote Gate 8 and stop.” Enrich the held Gate 8 DDL with tax fields **before** first production apply; promote Gate 8 + FK as one schema track; match EINs in a separate dry-run/apply track; switch hubs/counts last. **Labelling amendment (owner, 17 Dec):** verify via EIN/501(c)(3) what we can; for everyone else **say nothing** — no “unverified”, “not stated”, or similar public **or** admin strip (including think tanks, civil society, and consulting that works with nonprofits).

---

## 2. What was read (code / docs / held SQL)

### 2.1 Held Gate 8 (`infra/migrations/held/`)

| File | Role |
|------|------|
| `README.md` | Gate 8 held for T2-05; needs own apply approval after a read-only check; promote = move to `infra/migrations/`, list under `[active]`, PR, then separate production-apply approval |
| `gate8_organisations.sql` | `CREATE organisations (id, name UNIQUE, slug UNIQUE, type, website_url, status, timestamps)`; add nullable `organisation_id` on `sources` and `jobs`; insert one row per `btrim(sources.org_name)`; set type only when exactly one distinct non-blank `org_type`; slug from name with rank suffix; update sources then jobs from sources |
| `gate8_organisation_foreign_keys.sql` | `REFERENCES organisations(id) ON DELETE RESTRICT` on both tables — **after** backfill counts checked |

Explicit comments: do not fold case or merge spellings; keep `sources.org_name` / `jobs.org_name`; application must not execute these files.

### 2.2 Nonprofit / hubs today

- `is_us_domestic_nonprofit` / `_nonprofit_classified` in `apps/backend/app/landings.py`: US `country_iso`, not `un`, and (`org_type` in ngo/ingo/foundation/charity **or** name matches nonprofit/NPO/charity).
- Catalog SQL aliases **`s.org_type AS org_type`** — so production hubs follow **source** labels even though `jobs.org_type` is unused.
- Cohort doc: `docs/architecture/us-domestic-nonprofit-cohort.md` (v1; follow-on called out for Gate 8 / IRS).

### 2.3 Decisions already recorded (plan)

- **D-5:** Nonprofit = IRS 501(c)(3) charities, foundations, humanitarian orgs, **proven by stored EIN match**. Out of phase 1: universities/schools, hospitals/health systems, 501(c)(6), 501(c)(5).
- **D-3:** Count = open, US-located, verified 501(c)(3), UN excluded, seen recently, one per real job; remote US nonprofit counts (fully remote); non-US humanitarian without EIN → international.
- **T2-05 done-when (amended 17 Dec):** Open US jobs counted only for orgs with a stored EIN / 501(c)(3) match; for the rest say nothing (no unverified / not-stated strip).
- **T2-13:** `organisation_id` never written for new jobs — Gate 8 follow-on must persist it (plan decision).

---

## 3. Production read-only findings (17 December 2026)

### 3.1 Session proofs

Repeated across query batches:

- `transaction_read_only: on`
- `role: aidjobs_readonly`

Tunnel closed after the last batch (local port 15432 no longer listening).

### 3.2 Schema relevant to Gate 8 / EIN

| Check | Result |
|-------|--------|
| `organisations` table | **Does not exist** |
| `jobs.organisation_id` | **Does not exist** |
| `sources.organisation_id` | **Does not exist** |
| Columns named `ein`, `irs_status`, `nonprofit_verified`, `tax_id`, `ein_match_basis` (any public table) | **None** |
| `jobs.org_type` populated | **0 / 5,002** |
| `sources.org_type` populated | **125 / 143** |

### 3.3 Open-job counts

| Metric | Count |
|--------|------:|
| Open jobs (all) | 2,387 |
| Open jobs US (`country_iso` US) | 793 |
| Distinct `jobs.org_name` among open | 128 |
| Distinct `jobs.org_name` among US open | 82 |
| Active sources | 140 (plus 2 deleted, 1 paused) |
| Distinct active source org names | 140 |
| Sources with non-empty `org_name` | (all named sources; Gate 8 groups **142** distinct trimmed names across all statuses) |

US open by **source** `org_type`:

| source org_type | US open jobs | Distinct orgs |
|-----------------|-------------:|--------------:|
| ingo | 610 | 66 |
| un | 91 | 2 |
| foundation | 62 | 11 |
| (blank) | 30 | 3 |

US hub-eligible by source type only (`ingo`/`foundation`/`ngo`/`charity`, not `un`): **672** jobs. US open **not** hub-eligible by that rule: **121** (UN + blanks).

`jobs.org_type` split on open jobs: **100% blank** (2,387) — do not use job-column splits for reporting.

### 3.4 Gate 8 create estimate

Gate 8 inserts from **sources**, not from open jobs:

| Estimate | N |
|----------|--:|
| Organisations Gate 8 would create (`GROUP BY btrim(org_name)`) | **142** |
| Of which get a single non-null `type` | 124 |
| Of which `type` NULL (blank or conflicting source types) | 18 |
| Type preview: ingo / un / foundation / ngo / charity | 106 / 2 / 15 / 0 / 0 |
| Case/spelling near-dup groups (`lower(name)` with &gt;1 spelling) | **0** |
| Distinct source names with ≥1 open job | 128 |
| Open jobs with a non-empty source org name (would get `organisation_id` after Gate 8 job backfill) | 2,387 (all open in this snapshot) |

**Interpretation:** Applying Gate 8 as written is a **small, bounded** org census (~142 rows), not a large merge problem. It still leaves D-5 unmet.

### 3.5 Shared ATS sample — blank type / ambiguous employers

Open-job apply URL families (approx.):

| Family | Open jobs | Distinct orgs |
|--------|----------:|--------------:|
| un_careers | 572 | 2 |
| greenhouse | 567 | 45 |
| other | 443 | 22 |
| workable | 285 | 23 |
| lever | 153 | 13 |
| workday | 107 | 2 |
| bamboohr | 80 | 13 |
| teamtailor | 57 | 2 |
| icims | 55 | 3 |
| jobvite | 52 | 2 |
| personio | 10 | 1 |
| ashby | 6 | 1 |

**Employers on Greenhouse / Workable / Lever / Ashby with blank `sources.org_type` (names + open job counts only):**

| Open jobs | ATS | Employer name |
|----------:|-----|---------------|
| 50 | workable | CIMMYT (International Maize and Wheat Improvement Center) |
| 25 | workable | International Institute of Tropical Agriculture (IITA) |
| 15 | workable | Street Child |
| 12 | greenhouse | Larkin Street Youth Services |
| 11 | lever | Esalen Institute |
| 7 | lever | METR |
| 6 | ashby | The Agency Fund |

These blanks are **not proof of for-profit**; several are research / humanitarian brands. They show the failure mode T2-05 names: **shared ATS + missing or soft labels**.

**Commercial-leaning / ambiguous names seen on shared or adjacent ATS (heuristic only — not IRS proof):**

| Open jobs | US open | source org_type | Name | Notes |
|----------:|--------:|-----------------|------|-------|
| 10 | 0 | (blank) | Technopolis Group | Personio; consulting-style name |
| 7 | 7 | (blank) | METR | Lever; blank type, US-heavy |
| 11 | 11 | (blank) | Esalen Institute | Lever; blank type |
| 13 | 9 | ingo | National Public Radio | Greenhouse; labeled ingo (may be 501(c)(3) — EIN must decide) |
| 12 | 12 | ingo | Recidiviz | Greenhouse |
| 11 | 11 | ingo | Lucas Museum of Narrative Art | Lever |
| 18 | 4 | ingo | California Academy of Sciences | Greenhouse; museum/academy |
| — | — | (blank) | MicroSave Consulting | Active source, blank type; **0** open in this snapshot |

No open US employer name matched a crude `Inc./LLC/Corp/company/technologies/...` regex in this pass. **The risk is soft labeling (everything “ingo”), not a flood of obvious for-profit strings.**

### 3.6 Eighteen sources with blank `org_type`

ACTED; CDP Worldwide; CIMMYT …; Esalen Institute; Fondazione AVSI; Helvetas; IMPACT Initiatives; IITA …; Larkin Street Youth Services; Medair; Médecins du Monde; METR; MicroSave Consulting; One Acre Fund; Street Child; Technopolis Group; The Agency Fund; World Vision Australia.

Several of these are widely known nonprofits/INGOs that simply never got a hygiene label — another reason **EIN beats `org_type`**.

---

## 4. Gap vs D-3 / D-5 / T2-05 done-when

| Requirement | Today | After Gate 8 as held | After T2-05 as intended |
|-------------|-------|----------------------|-------------------------|
| Org entity table | Missing | Present (~142 rows) | Present |
| `organisation_id` on jobs/sources | Missing | Backfilled once; **new crawls still need writers (T2-13)** | Written on persist |
| EIN / IRS status / match basis | Missing | Still missing | Stored |
| Public nonprofit cohort = verified 501(c)(3) | Uses source `org_type` + name pattern | Same unless code changes | EIN match only |
| Unmatched remainder | Soft labels today | Same | Say nothing (no unverified strip) |
| Counts will drop | N/A | N/A | Likely sharp drop until matching + onboarding catch up |

**Conclusion:** Promoting held Gate 8 without EIN fields and without a cohort-rule change would **not** close T2-05 and could create a false sense of “organisations are done.”

---

## 5. Recommended T2-05 plan outline (for owner **plan** approval)

Recommendation order — **do not apply anything until the owner approves this plan, then approves each apply step.**

### Slice A — Docs + schema design (code PR, no prod DDL)

1. Extend the Gate 8 design (or a follow-on migration drafted **with** Gate 8) so `organisations` carries at least: `ein` (nullable text, unique when set), `irs_subsection` / status, `ein_match_basis` (enum/text: e.g. `irs_bmf_name`, `manual`, `unmatched`), `ein_matched_at`, optional `excluded_reason` (university/hospital/c6/c5 per D-5).
2. Keep Gate 8 name grouping rules as written (no case-fold merge) unless the owner explicitly wants a merge pass later.
3. Record that `jobs.org_type` is unused; source of truth for legacy labels remains `sources.org_type` until cohort reads organisations.
4. Contract note for T2-13: after Gate 8, persist must set `organisation_id` (or the column stays NULL forever).

**Recommend:** put tax columns on `organisations` **in the same first apply** as table create (enriched held SQL), so production is not applied twice for one feature. Alternate (acceptable but noisier): promote Gate 8 as-is, then immediate second migration for EIN columns before any cohort switch.

### Slice B — Promote Gate 8 (DDL PR + separate prod apply)

1. Move enriched `gate8_organisations.sql` (and later FK file) from `held/` → `infra/migrations/`, update `manifest.txt` `[active]` / `[held]`.
2. Production: migrate **check → apply** as `aidjobs` migrate role (existing T1-05 runner); prove org row count (~142), source/job `organisation_id` fill rates; **then** apply FK file.
3. No cohort behaviour change in this slice.

**Slice B readiness (17 Dec 2026):** organisations SQL promoted to `infra/migrations/` + `[active]`; FK stayed `held/` + `[held]` for that PR. Merge of the organisations promote PR applied organisations DDL on Lightsail (`AIDJOBS_MIGRATE_DB_URL` set).

**Gate 8 FK promote (17 Dec 2026):** see `t2-05-gate8-fk-promote-2026-12-17.md` — FK moved to `[active]`; merge/deploy applies FK (merge-tied).

### Slice C — EIN match pipeline (dry-run default; apply own approval)

1. Read-only / dry-run matcher against a chosen IRS dataset (owner decision: EO BMF extract vs paid API vs manual CSV for the ~140 orgs first).
2. Write only organisation tax fields (not jobs), as `aidjobs_app`, after backup.
3. Publish admin or mail counts: matched / unmatched / excluded-by-D-5 / ambiguous.

**IRS EO BMF path (17 December 2026):** free regional CSVs `eo1`–`eo4`, refresh via `python tools/survey/us_state_counts.py download`, cache under gitignored `tools/survey/raw/`. Active STATUS `01`/`02`/`25`; 501(c)(3) is `SUBSECTION == '03'`; D-5 exclusions reuse the survey script patterns — not a paid API. Full note: `docs/architecture/t2-05-slice-c-irs-bmf-path-2026-12-17.md`.

**Production dry-run (17 December 2026):** 59 matched / 81 unmatched / 2 ambiguous / 0 D-5 excluded — `docs/architecture/t2-05-slice-c-ein-dryrun-2026-12-17.md`. No `--apply` yet.

### Slice D — Cohort rule + surfaces (code PR; catalog rebuild after merge is ops, ask first)

1. `is_us_domestic_nonprofit` (and frontend hub mirror) reads **verified EIN match** for any public “nonprofit” claim and for D-3 strategy counts.
2. For orgs without a verified match: **say nothing** — no “unverified”, “not stated”, or similar public or admin strip (owner amendment 17 Dec). Soft name/`org_type` patterns are not a public nonprofit claim.
3. UN hub unchanged (`org_type == un` / UN sources).
4. Expect verified US nonprofit open count to start near **0** until Slice C has matches — do not flip public / marketing copy until the floor in §7 (N=100 verified US open jobs **or** M=40 matched orgs).

### Slice E — Hygiene that is not Gate 8 apply

1. Fill or review the **18 blank `org_type` sources** (labels only; does not satisfy D-5).
2. Flag shared-ATS blanks and consulting-style names for manual review (Technopolis, MicroSave, METR, etc.).
3. T2-13: write `organisation_id` on insert/update once orgs exist.

### Explicitly out of this investigate step

- Gate 8 production apply  
- Any jobs-table write or crawl  
- Code PR from this agent  
- Claiming public “nonprofit by tax record” before Slice C+D  

---

## 6. Risks and count impact

- **Credibility:** Shipping “organisations” without EIN invites treating Gate 8 as D-5 done — it is not.
- **Launch maths:** Strategy 3,000 is defined on verified EIN jobs (D-3/D-5). Today’s ~672 US hub-pattern jobs are an **upper soft ceiling**, not the verified count; verified starts at 0.
- **False friends:** Museums, media, institutes, and blank international research centres sit on Greenhouse/Lever/Workable; EIN + D-5 exclusion list must decide, not `ingo`.
- **FK timing:** Applying FKs before backfill completeness would block writes; held README already sequences FK after counts.
- **Persist gap (T2-13):** Without a writer, new jobs after Gate 8 will have NULL `organisation_id` and drift from sources.

---

## 7. Owner decisions (plan approval 17 December 2026)

**Plan approved** for T2-05 as §7 recommendations **plus** the labelling amendment below. Plan approval ≠ Gate 8 DDL apply ≠ EIN backfill apply ≠ cohort behaviour merge.

| # | Decision | Outcome (17 Dec 2026) |
|---|----------|------------------------|
| 1 | **Scope of first DDL** | **Taken:** enrich Gate 8 with EIN/IRS columns **before** first production apply (Slice A held SQL). |
| 2 | **Cohort cutover / labelling** | **Taken (amended):** hard switch any public “nonprofit” claim to EIN/501(c)(3) verified only. For everyone else (including think tanks, civil society, consulting that works with nonprofits) **say nothing** — no “unverified”, “not stated”, or similar strip on public **or** admin surfaces. |
| 3 | **Minimum verified floor before marketing copy** | **Taken:** N=**100** verified US open jobs **or** M=**40** matched orgs (whichever the owner uses as the gate). |
| 4 | **EIN data source for Slice C** | **Taken:** IRS EO BMF first for the ~140 names. |
| 5 | **D-5 edge classes** | **Taken:** museums / media / institutes **in** if 501(c)(3) matched; universities / hospitals **out** (even if 501(c)(3)). |
| 6 | **Blank-type / consulting / soft labels** | **Taken under #2:** out of the nonprofit claim until EIN-proven; stay crawlable; **say nothing** until matched (no unverified strip). |
| 7 | **T2-13** | **Taken:** persist writes `organisation_id` in a Gate 8 follow-on (not Slice A). |
| 8 | **Apply sequence authority** | **Taken:** four separate named approvals remain — (a) plan (done this batch), (b) Gate 8 DDL apply, (c) EIN backfill apply, (d) cohort behaviour merge. |

---

## 8. Suggested next step for control room / owner

1. ~~Owner reviews this report and answers §7.~~ **Done 17 December 2026.**  
2. Execution chat opens **Slice A** PR only (docs + enriched migration files + tests; still no prod apply).  
3. After Slice A merge + named apply ok → Slice B production apply → Slice C dry-run → …  

**This file remains the investigate + plan-decision record.** It is not Gate 8 apply approval and not EIN / cohort apply approval.

---

## Appendix A — Query hygiene

- Role: `aidjobs_readonly` only  
- `conn.set_session(readonly=True)` + `SHOW transaction_read_only` → `on`  
- Counts and employer **names** only; no row dumps of descriptions/URLs beyond truncated apply-host samples in the agent workspace  
- Tunnel closed when finished  

## Appendix B — Cross-checks with prior measurements

Earlier ledger/D-7 notes (mid-December) cited ~2,285–2,386 open and ~757 US. This snapshot: **2,387** open, **793** US — consistent with post–D-7 recovery growth, not a definition change. Prior “organisations table missing” finding still true.
