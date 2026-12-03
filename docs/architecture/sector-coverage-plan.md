# Sector coverage plan — job, organisation, and role layers

**Status:** Approved by the user, 2 December 2026. Packages 0–1 merged as `e064049` (PR #284). **Package 2 Done** — `94ea114` (PR #288). **Package 4 Done** — `0059c5f` (PR #292). **Package 3 Done** — `565c3aa` (PR #294 at approved head `b1f8a1d6dc83f62c25d9d5f5ef501df25ad0271d`, 2 December 2026). Held-out G1 after Package 3: **NOT PASSED** (domain **52.4%** 11/21). **G2 (job-layer SDG) scored on the same labels, 3 December 2026: NOT PASSED** (**60.0%** 9/15; need ≥92%; support false job-SDG = 0). **Freeze (user, 3 December 2026):** stop further sector/SDG packages for now; keep public UX as shipped (job + org SDG chips with provenance tooltips); no hide-job-SDG package; open-ended r5 stays paused; Package 5 only if asked later. Soft residual remains role-chip ≥50% (unstarted). Decisions D1–D8 accepted as written.

**Place in the order:** Growth plan section 7, after go-live (7a Done) and alongside 7b / source growth. This replaces the previous default next step of “precision round 5” on the Tier-1 job lexicon alone. It does **not** override `aidjobs-migration-contract.md` or `crawler-completion-plan.md`; contract or UX amendments named below need the user’s explicit approval with this plan or a named follow-up.

**Related state (Verified, 2 December 2026):** PR #275 (precision r4) merged to `main` as `3144273` at approved head `706b86fcf51170710f40710b7d4723c199618647`. Post-merge read-only dry-run + multi-persona gate (A–E + chair): consensus **71.4% domain / 76.9% SDG** — **NOT PASSED** (need ≥90% / ≥92%). Sample: 65 stratified / 1,220 open; **12** with a job-level sector, **11** with an SDG, **27** role-only, **26** with neither sector nor role from the classifier. Ledger tip catch-up for #275 + this gate is **Package 0** below (docs only).

---

## 1. Why this plan exists

### 1.1 What we learned from four precision rounds

Rounds 1–4 improved some false chips (fundraising/CDO, Ops Manager, body-only Public Health, CP+MHPSS, agri vs weak livelihoods). The gate still fails, and the failing set keeps shifting: new employers and thin titles appear in each stratified sample. Regex rounds optimize a **thin predicted slice** (~12 of 65 jobs) while **~80% of the sample** never gets a job-level sector. At 10,000 open jobs that pattern would leave the public site looking empty on sector/SDG — which undermines AidJobs’ purpose (facts that place a job on the aid map: growth plan decision 5; demo direction “sector with SDG where clear”).

### 1.2 What the product actually needs

- Seekers browsing “Education” or “WASH” should find a **dense** list, not a handful of lexicon hits.
- Cards and job panes should **almost never feel blank** on thematic placement.
- Credibility still matters: a chip that claims *this role delivers Education* must stay strict. A chip that says *this employer works in Education* is a different claim and can cover far more jobs.

### 1.3 External practice (for orientation, not a mandate)

OECD DAC / IATI treat **sector** as the taxonomy of the area of work and **SDG** as an optional policy tag — not a twin that must fire whenever a sector does. Humanitarian and many cross-cutting seats often have **no** unique SDG. That matches our existing `DOMAIN_PRIMARY_SDG` entries that map to `None` (MEAL, Humanitarian Response, Innovation).

### 1.4 What this plan is not

- Not another enrichment-version arms race on job text alone (“r5”).
- Not storing classification columns on `jobs` (growth plan decision 14 / UX-08 item 11 amended: facts worked out when read, in-memory cache; no historical normalisation rewrite under contract §4 without its own approval).
- Not a taxonomy editor or `organisations` table revival (contract §5: fixed lists in code with tests).
- Not AI enrichment for public chips (Tier-1 / fixed rules only for this path).

---

## 2. Product principles (recommended)

1. **No empty impression.** The public UI never shows “Not stated”, “Unclassified”, or “None” for sector/SDG. (This **amends** the demo’s Sector filter “Not stated” and the direction note that the rest are “Not stated” — `public-ux-direction.md` § Sector / title-fact filters. Recorded as a product reason under contract rule 15 when this plan is approved.)
2. **Provenance over silence.** Every thematic signal carries a layer: **job**, **organisation**, or **role**. Seekers can tell whether the chip describes the seat or the employer.
3. **Empty-over-wrong only for job-level programme claims.** Prefer no *job* sector/SDG chip to a false “this role delivers X.” Organisation focus and role chips fill the gap instead.
4. **Sector primary; SDG optional.** SDG appears only when a kept **job** sector has a clear primary map, or when an **organisation** profile explicitly lists SDGs. Sector-without-SDG is success (MEAL, many humanitarian seats, org focus without goal tags).
5. **Sector + role is allowed.** Support seats may show organisation (or job) sector **and** role (e.g. WASH + HR). Role-only alone is only when neither job nor org earns a sector yet.
6. **Job beats organisation.** If the job classifier is confident, its sector/SDG replace org fallback for that job’s primary chips. Org focus may still appear as secondary “also works in” only when distinct and useful (phase 2+; not required at launch of this plan).
7. **Coverage is a first-class metric.** Precision on job chips stays gated; **share of open jobs with at least one thematic placement** (job sector, org sector, or role) is tracked and targeted.

---

## 3. Three layers

### 3.1 Job layer (existing Tier-1 classifier, tightened later)

| Field | Meaning |
| --- | --- |
| `impact_domain` | Programme sector(s) this **seat** delivers or is embedded in |
| `sdgs` | Optional goals derived from kept job domains (`DOMAIN_PRIMARY_SDG`) |
| `functional_role` | How they work (HR, IT, Ops, MEAL function, etc.) |

**Sector + role:** If title/body place a support function inside a programme home (“WASH Logistics Officer”, “Education HR Partner”), keep **both** job sector and role. Suppress job sector only when support duties have **no** programme home in the job text (generic HR/IT/fundraising) — then fall through to org + role.

**SDG:** Never invent for support-only seats. Domains with primary `None` stay sector-only.

### 3.2 Organisation layer (new — the coverage engine)

A **fixed library in code** (contract §5), keyed first by stable `sources.id` when known, else by normalised `org_name` / source display name used in crawls.

Per employer / careers site (one row per live source at minimum):

| Field | Rules |
| --- | --- |
| `org_sectors` | 1–3 fine domains from `CANONICAL_IMPACT_DOMAINS`, or 1–3 **browse sectors** once §4 ships — recommendation: store **browse sectors** for filters + up to 3 fine domains for detail |
| `org_sdgs` | 0–3 SDG numbers the **organisation** publicly prioritises; empty allowed |
| `evidence` | Short citation string for maintainers (About URL, strategy page); not shown on public cards by default |
| `confidence` | `high` \| `medium` (medium = softer UI; still shown) |

**When applied:** If the job layer has no sector (or only low-confidence / wiped), attach org sectors (and org SDGs if present) as **organisation-focus** facts.

**Multi-mandate orgs (UNICEF, Oxfam, …):** Prefer **2–3** top public mandates, not a dump of every theme. Diversified employers may use browse-level only (e.g. Humanitarian + Development) until fine domains are curated.

**Commercial / mixed employers (e.g. British Council teaching):** Org focus must match what AidJobs intends to surface (education / cultural relations), not invent humanitarian SDGs. If an employer is in-scope only for a slice of roles, document that in `evidence`.

### 3.3 Role layer (existing + pairing)

Always emit role when the title matches non-programmatic or MEAL-function patterns. Pair with job or org sector whenever either exists:

| Situation | Chips |
| --- | --- |
| Programme delivery, clear domain | Job sector (± SDG); role optional |
| Support + programme home in job text | Job sector + role; no SDG unless delivery |
| Support + no programme home; org known | **Org sector** + role; org SDGs optional as org focus |
| Support + no programme home; org unknown | Role + other facts (country, contract, grade) — still no “empty sector” label |
| Unknown everything thematic | Country / org name / contract / deadline only; no sector row, no “Not stated” |

---

## 4. Browse sectors (coarse map)

**Recommendation:** Introduce **10 browse sectors** for the Sector filter and landings; keep the 32 fine domains for job-pane detail and job-layer classification.

| Browse sector | Fine domains (examples) | Default SDG if job-level and clear |
| --- | --- | --- |
| Health | Public Health, Disease Control, SRH, MHPSS | 3 |
| Education | Education Access & Quality, EiE | 4 |
| Protection | Child Protection, GBV, Human Rights, Disability, Indigenous | 16 / 5 / 10 as mapped today |
| WASH & water | WASH, Water Resource Management | 6 |
| Food & agriculture | Food Security & Nutrition, Agriculture & Livelihoods | 2 |
| Climate & nature | Climate & Environment, Adaptation, DRR, NRM/Biodiversity, Energy | 13 / 15 / 7 |
| Humanitarian | Humanitarian Response, Shelter & CCCM, Migration/Refugees | often none |
| Peace & governance | Peacebuilding/Governance, Anti-Corruption, Social Protection | 16 / 1 |
| Economic opportunity | Economic Recovery & Jobs, Urban Resilience, Digital Development | 8 / 11 / 9 |
| Evidence & learning | MEAL | none |

Innovation & HCD → Evidence & learning or Economic opportunity by job text; default Evidence.

**Filter UI:** one multi-choice list of browse sectors (replacing a flat 32-way list and removing “Not stated”). Fine domain can appear on the job pane under the browse chip when job-layer confidence is high.

---

## 5. Merge rules (deterministic)

Compute in order inside the shared facts module (W-42 path / `sector_classifier` + new org library):

1. Run job classifier → `job_domains`, `job_sdgs`, `roles`, confidences.
2. Look up org profile → `org_sectors`, `org_sdgs`.
3. **Primary sector display**
   - If any `job_domains` kept → those are primary; provenance `job`.
   - Else if `org_sectors` → those are primary; provenance `org`.
   - Else → no sector chips (do not render a sector row).
4. **Primary SDG display**
   - If provenance `job` and `job_sdgs` non-empty → show those; provenance `job`.
   - Else if provenance `org` and `org_sdgs` non-empty → show those; provenance `org`.
   - Else → no SDG badge (sector-only or no thematic SDG).
5. **Roles** always attach when present; never clear sectors solely because a role matched, except where today’s support wipe is replaced by: wipe **job** domains that came only from org-mission boilerplate, then allow **org** fallback (§3.1).
6. Cap: max 2 primary sector chips, max 2 SDG badges, max 2 role chips (same spirit as today’s `_MAX_DOMAINS` / `_MAX_SDGS`).

Output shape (additive to today’s facts; names indicative):

```text
sector_primary: [{ id, label, browse, provenance: "job"|"org" }]
sdg_primary: [{ n, provenance: "job"|"org" }]
roles: [...]
sector_job: [...]          # raw job layer (for admin / debug)
sector_org: [...]          # raw org layer
```

---

## 6. UX copy and surfaces

### 6.1 List row

Keep: organisation, place, days left. Thematic line:

- Prefer **one** browse sector label; if provenance `org`, use quieter styling or a short suffix only where space allows on desktop (recommendation: **same chip, tooltip** “Organisation focus” vs “This role” — no permanent “Org:” prefix on the list, to avoid clutter).
- SDG icon/number **only when** `sdg_primary` non-empty (“SDG where clear”).

### 6.2 Job pane / facts summary

- Sector chip(s) with hover/focus text:
  - Job: “This role’s programme area.”
  - Org: “This organisation works in this area; the posting does not place the role more narrowly.”
- SDG chip(s) with the same provenance sentence.
- Role chip(s): “Function: …”
- Never a chip or row that reads empty/not stated.

### 6.3 Sector filter

- Choices = browse sectors with counts.
- A pick matches jobs whose **primary** sector (job or org) maps to that browse sector.
- **Recommendation (launch of this plan):** one combined count (job ∪ org). A later toggle “Role in this sector only” (job provenance only) is optional post-launch.
- Remove “Not stated” from Sector and from any thematic title-fact control. Other facts (contract, level, …) may keep a neutral “Any” clear state, not labelled as missing data on the job.

### 6.4 Landings / SEO (growth plan 4.5)

- Organisation landings can list org focus in intro copy.
- Sector landings (after marketing launch / step 8) count jobs by primary browse sector (job ∪ org) so pages clear the minimum job count sooner.
- SDG landing pages stay deferred (growth plan).

---

## 7. Coverage targets

Measured on active open jobs, read-only sample + full cache stats after Package 2.

| Metric | Current (v5 sample, n=65) | Target after Package 2 (org library for all live sources) | Target at ~2,000–10,000 jobs |
| --- | --- | --- | --- |
| ≥1 primary sector (job or org) | ~18% job-only | **≥85%** | **≥90%** |
| ≥1 role chip | ~42% | ≥50% | ≥50% |
| ≥1 thematic placement (sector or role) | ~60% | **≥95%** | **≥97%** |
| Job-layer sector precision (persona gate) | 52.4% after Package 3 (fail; was 71.4% post-#275); **G2 SDG 60.0%** (fail; freeze 3 Dec 2026) | **≥90%** before promoting job chips aggressively in UI | maintain ≥90% |
| SDG shown | ~17% | No floor; quality only | No floor |
| Visible “empty/not stated” sector UX | demo had it | **0** | **0** |

Jobs without sector after Package 2 should still show org name, place, deadline, and role when known — never a vacant sector label.

---

## 8. Gates (split)

| Gate | What | Bar | Blocks |
| --- | --- | --- | --- |
| **G0 — Org library QA** | Spot-check org profiles vs public About (maintainer + one independent pass on a sample) | No wrong high-confidence org sector on sampled sources | Shipping org fallback on public |
| **G1 — Job sector precision** | Same multi-persona method on **job-layer** domains only; held-out sample preferred | ≥90% domain; empty over wrong; support false job-SDG = 0 | Treating job chips as high-trust in UI copy |
| **G2 — SDG precision** | Job-layer SDGs only | ≥92% | Showing job SDG badges widely |
| **G3 — Coverage** | Cache stats on all open jobs | §7 targets | Calling coverage “done” in the ledger |

**Immediate change:** Stop blocking all sector UX on G1∧G2. Ship **org + role coverage** under G0 + G3; keep job chips honest under G1; defer hard G2 until after G1 or accept sector-without-SDG as the default public story (recommended).

Precision “r5” becomes **optional Package 3**: only the four consensus FP rules from the #275 gate (Disability from EDI boilerplate; agri seat vs Economic Recovery when “employment opportunities” is weak; Evidence title ≠ MEAL without M&E duties; corporate “governance” ≠ Peacebuilding), as general rules — not an open-ended lexicon expansion.

---

## 9. Engineering fit (contract-safe)

| Concern | Approach |
| --- | --- |
| Storage | No new columns on `jobs`. Org library = Python module(s) + tests. Facts still computed into the W-42 in-memory cache. |
| Keys | Prefer `source_id` UUID string; fallback normalised org name. Admin/onboard checklist: “set org focus” when adding a source (W-40), without a taxonomy editor UI in v1 (code PR or small JSON/YAML loaded by code — **recommendation: Python dict in repo** for reviewability). |
| Crawl | No crawl required to refresh facts after library/classifier change (cache rebuild on deploy / crawl / startup as today). |
| Admin | Read-only display of provenance on job detail / simulate later; no bulk DB write. |
| AI paths | Unchanged and not used for these public chips. |
| Secrets | Org evidence URLs are public; no secrets in the library. |

---

## 10. Work packages (order)

Each package is its own PR (or docs-only PR). User approves this plan once; then named-head merge per PR. Start Package 1+ in a **new chat** with this file + ledger as handover (operating convention).

### Package 0 — Records (docs only) — **in this PR**

- Ledger: PR #275 merge, post-merge gate NOT PASSED (71.4% / 76.9%), FP list, pointer to this plan.
- Note pause of open-ended precision rounds in favour of coverage layers.
- Independent review: none (docs).

### Package 1 — Contract / UX direction amendments (docs) — **in this PR**

- Record rule-15 / UX amendments: remove thematic “Not stated”; provenance tooltips; sector filter = browse sectors; org-focus fallback.
- Growth plan measurement bullet for coverage §7.
- Independent review: none for this docs record (plan already user-approved; amendments stay within that plan).

### Package 2 — Organisation focus library + facts merge (code) — **Done** (`94ea114`, PR #288)

1. `org_focus` module: profiles for **every live source** at merge time (read-only admin/list from ledger “Live sources”; curated sectors/SDGs).
2. Browse-sector map from fine domains.
3. Merge rules §5 wired into the facts assembly path used by search/jobs (W-42).
4. Frontend: consume provenance; remove “Not stated” from Sector; tooltips; list/pane chips.
5. Tests: merge precedence; org fallback when job empty; job overrides org; role+org pairing; no SDG on support job layer; browse mapping.
6. Read-only coverage script (like evaluate_sector_classifier) printing §7 stats via `with-readonly-db.ps1` + local classify/org merge (no DB write).
7. Independent review: **Always** (public surface + classification behaviour).
8. Live check: sample search cards show org focus on thin titles; no “Not stated”; spot-check 10 sources.

### Package 3 — Job-layer FP rules — **Done** (`565c3aa`, PR #294)

- Four general rules from #275 consensus FPs (§8): EDI Disability wipe; agri vs weak “employment opportunities” ER; Evidence title ≠ MEAL without M&E duties; corporate governance ≠ Peacebuilding. `ENRICHMENT_VERSION` 6. Not an open-ended lexicon expansion.
- Job-sector re-gate (G1) on a held-out sample after merge (dry-run only): open 1285→65; **17** predicted; A–E+chair; **NOT PASSED** — domain **52.4% (11/21)**; SDG trail 60.0% (9/15); classifier support false job-SDG = 0. In-sample win: Enveritas Agriculture only. Residual FPs include EDI Disability, Evidence→MEAL, corporate governance→Peacebuilding, plus support/org-bleed cases (IT, accounting, cash liquidity) and thin Education misfires (First Aid Trainer; Museum Store Intern).
- **G2** on the same held-out SDG labels (3 December 2026): **NOT PASSED** — **9/15 = 60.0%** (bar ≥92%). User freeze the same day: no further sector/SDG work; public chips unchanged.
- Independent review: classifier change → **Always** (APPROVE after must-fixes).

### Package 4 — Onboarding habit — **Done** (`0059c5f`, PR #292)

- W-40 Add source / successful probe: short checklist that org focus must be added in `core/org_focus` in the same PR as onboard records when feasible, else the next code PR before treating coverage as complete.
- Ledger durable onboard template: probe → pending → activate → first crawl → review → org focus profile → re-run `evaluate_sector_coverage.py`; fail if `sources_missing_org_focus` > 0 for newly active sources. Prefer documented read-only post-onboard run over a new CI job.
- No schema; library module API unchanged.

### Package 5 — Later (not in this approval unless asked)

- “Job only” filter toggle; secondary “also works in” org chips; SDG G2 push; sector landings count job∪org; affiliate-specific profiles under one parent brand.

---

## 11. Scenarios (acceptance checklist)

| # | Scenario | Expected |
| --- | --- | --- |
| 1 | WASH Officer, clear duties | Job WASH (± SDG 6); provenance job |
| 2 | HR Manager, generic, org = WaterAid | Org WASH (or Health/WASH browse) + role HR; tooltip org |
| 3 | WASH Logistics Officer | Job WASH + role logistics/ops; no SDG unless delivery |
| 4 | MEAL Advisor, monitoring duties | Job MEAL; no SDG |
| 5 | Evidence director, About-only mission text | No false job MEAL if rules say so; org focus (e.g. Health + Agriculture for EAII) + role if any |
| 6 | Enveritas Impact Analyst agri seat | Job Agriculture (± SDG 2); not Economic Recovery; org reinforces agriculture |
| 7 | IsDB corporate services | Role + org focus (development finance / governance browse as **org**, not job Peacebuilding) |
| 8 | Arts Manager peacebuilding + EDI line | Job Peacebuilding (± 16); not Disability from EDI boilerplate |
| 9 | British Council teacher | Job or org Education; careful SDG 4 only if earned |
| 10 | Org not yet in library, role known | Role + place/deadline; no sector chip; no “Not stated” |
| 11 | Org not in library, nothing else | Org name + place + deadline only |
| 12 | Job sector disagrees with org | Job wins for primary chips |
| 13 | Filter “Education” | All primary Education (job or org) |
| 14 | Support job with job SDG | Must be 0 (G1) |
| 15 | Cache rebuild after library edit | New focus visible without DB migration |

---

## 12. Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| Org focus misleads (“this job is WASH”) | Provenance tooltip + quieter org styling; copy in §6 |
| Multi-mandate org over-tagged | Cap 3; prefer browse-level for UN/INGO conglomerates |
| Library drift as sources onboard | Package 4 checklist; coverage script in CI or weekly read-only |
| Frontend shows empty string | Explicit tests: omit section if no primary sector |
| Scope creep into DB storage | Out of scope; revisit only with §4 approval |
| Job lexicon still noisy | Package 3 + G1; org layer still carries coverage |

---

## 13. Decisions (recommendations)

| # | Decision | Recommendation |
| --- | --- | --- |
| D1 | Pause open-ended precision r5; adopt coverage layers | **Yes** |
| D2 | Remove thematic “Not stated” from public UX | **Yes** (rule 15 / direction amendment) |
| D3 | Org focus library in code, not DB | **Yes** (decision 14 / §5) |
| D4 | Sector filter uses browse sectors; job∪org | **Yes** |
| D5 | Ship Package 2 before G1 passes | **Yes** — org/role coverage first; job chips already partial |
| D6 | Defer hard SDG gate (G2) | **Yes** — sector-without-SDG is normal |
| D7 | List row: same chip, tooltip for provenance (no “Org:” prefix) | **Yes** |
| D8 | Package 3 FP rules in same approval wave | **Yes, after Package 2** (optional same week) |

Ask only if rejecting a recommendation; otherwise approving this plan accepts D1–D8.

---

## 14. Approval

**Approved by the user, 2 December 2026** (plan + Packages 0–1 together). Package 2 follows in a new chat after this records PR merges at a named head. Package 3 optional after 2; Package 4 as process; Package 5 later.
