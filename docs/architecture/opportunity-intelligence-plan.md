# Opportunity Intelligence — parked product direction

**Status:** **Parked for later** (recorded 5 December 2026). Not in the current growth-plan order. Do **not** start investigation or build until the user asks, and only once AidJobs holds a considerably larger open-job set than today (~1.5k open / ~3k descriptions as of recording).  
**Place:** Follow-on to contract coverage and public Contract filters. Does **not** override `aidjobs-migration-contract.md` or `crawler-completion-plan.md`. Complements `contract-coverage-plan.md` (honest Employment Type only) and `public-filter-consistency-plan.md` (Package D/E UX for unspecified contract).  
**Recorded from:** User product recommendation, 5 December 2026 (chat). Categories below are **illustrative**; final taxonomies must be derived from language in AidJobs’ own job descriptions before build.

---

## 1. Problem this solves

Contract type is not the same as job type. A job description often says a lot about the nature of an opportunity without stating the contractual arrangement. Forcing every job into Fellowship / Internship / Consultancy / Temporary / Fixed-term invents facts and damages trust.

Contract coverage (PR #352) already harvests **explicit** contract signal only. A large share of open jobs still have no mappable Employment Type. The answer is not more contract buckets; it is a richer, independent classification model.

---

## 2. Direction (user, 5 December 2026)

Move from a single **Contract Type** facet toward an **Opportunity Intelligence** model: several independent dimensions, each with its own honesty rules.

**Do not** invent 20–30 contract types to compensate for missing employer contract wording.

**Signature feature:** **Opportunity Format** — classify work from responsibilities, objectives, deliverables, and organisational context, even when Employment Type is unknown.

**Prerequisite before build:** survey patterns in a large enough description corpus; refine categories from real wording rather than freezing the illustrative lists below.

---

## 3. Three-layer architecture (preferred)

Keep dimensions **independent** in storage and APIs.

| Layer | Question | Cardinality (intent) |
| --- | --- | --- |
| **1. Employment Type** | What contractual arrangement is offered? | One value (or unknown) |
| **2. Opportunity Format** | What kind of opportunity / work is this? | Multiple allowed |
| **3. Opportunity Characteristics** | What should candidates expect? | Multiple signals / tags |

A job may have one Employment Type, several Opportunity Formats, and several Characteristics. Never convert an inferred format into a contractual fact.

### 3.1 Layer 1 — Employment Type

Improve the existing taxonomy; remain conservative.

Illustrative set:

- Fellowship  
- Internship  
- Consultancy  
- Temporary  
- Fixed-term  
- Permanent (**add** when product agrees — out of contract-coverage v1; see that plan’s P3/P4)  
- Not specified by employer  

**Honesty:** classify Employment Type only with sufficient evidence. Prefer Explicit over Inferred; prefer Unknown over guesswork. Full-time / hours-of-work strings stay non-contract (contract-coverage P2).

### 3.2 Layer 2 — Opportunity Format

Applies to almost every job with a usable description, including those with no stated contract.

Illustrative categories (not all mutually exclusive):

| Opportunity format | What it identifies |
| --- | --- |
| Programme-based | Work connected to implementing a programme |
| Project-based | Work tied to a specific project or deliverable |
| Operational | Ongoing organisational operations |
| Research & Policy | Research, analysis, advocacy and policy work |
| Technical Specialist | Specialist expertise or technical functions |
| Field-based | Direct field implementation and community engagement |
| Strategic & Leadership | Organisational leadership and strategic responsibilities |
| Grant-funded | Roles associated with grants or funded initiatives *(overlap with funding characteristics — resolve in taxonomy survey)* |
| Capacity Building | Training, institutional development and technical assistance |

Example display when Employment Type is unknown:

> **Programme Manager – Climate Resilience**  
> Programme-based · Field-based · Grant-funded  
> **Contract information:** Not specified by employer  
> Classification based on responsibilities and programme context in the job description.

### 3.3 Layer 3 — Opportunity Characteristics

Signals beyond title and contract. Illustrative families:

**Duration signals** (separate attribute; not a contract type)

| Classification | Detection logic (intent) |
| --- | --- |
| Ongoing / No end date mentioned | No fixed duration or end date identified — **does not mean permanent employment** |
| Time-bound | Explicit duration (e.g. 12 months) |
| Short-term assignment | Short assignment or limited engagement |
| Project-linked | Employment explicitly linked to project completion |
| Seasonal | Seasonal or recurring programme |
| Duration unspecified | No reliable duration information |

**Work environment / modality / travel**

- Remote / Hybrid / On-site (align with existing remote-modality work; do not fork detectors without a plan)  
- Field deployment  
- Travel requirements  

**Funding context** (only when the funding source is **explicitly** identifiable in the advert — never infer EU-funded merely because the organisation receives EU grants)

- EU-funded, UN-funded, Grant-supported, Multi-year programme, …

**Nature of work / career**

- Research-intensive, Technical advisory, Policy development, Service delivery  
- Early-career opportunity, Leadership role, Specialist position, Entry-level  
- Seniority / experience requirements  

**Opportunity Intelligence tags** may combine the above for discovery, matching, and filtering.

---

## 4. Frontend for jobs without contract details

Change presentation; do **not** hide unspecified jobs or invent Employment Type.

Recommended pattern (illustrative counts):

- Contract facet shows positive Employment Types with counts.  
- Jobs with no specified contract remain in the inventory by default when no Contract filter is selected.  
- Prefer a small **Include opportunities without specified contract details** toggle (or include-by-default) over a prominent standalone **Not stated** category in the main filter.  

Align with Package D/E in `public-filter-consistency-plan.md` when that ships; this plan may refine copy and include-behaviour for Employment Type specifically.

---

## 5. Pipeline and classification states

Extend the **existing** crawl / extraction / classification path. Do **not** add a second independent pipeline.

For every job, extract fields along the lines of:

| Field | Example |
| --- | --- |
| `employment_type` | null |
| `opportunity_format` | `programme_based` (multi) |
| `duration_signal` | `12_months` / time-bound |
| `work_environment` | `field_based` |
| `seniority` | `mid_level` |
| `funding_context` | `eu_funded` (only if explicit) |
| `evidence` | Quote or pointer supporting the label |
| `confidence` | 0.94 |

**Classification states** for each label:

- **Explicit** — directly mentioned in the job description (or structured employer field).  
- **Inferred** — identified from contextual evidence.  
- **Unknown** — insufficient evidence.  

Evidence must be stored or reconstructible for audit. Employment Type stays especially conservative.

Schema, persist vs read-time derivation, AI vs rules, and contract §5 taxonomy rules are **open** until an investigation and approved build plan. Contract today allows fixed lists in code with tests for organisation types, sectors/SDGs, functions, levels/grades, and contract types; new dimensions likely need a contract note when implementation starts.

---

## 6. Longer-term product (market intelligence)

Once layers are reliable at scale, AidJobs can answer aggregate questions such as:

- How many climate-related positions are project-based?  
- Which organisations recruit the most consultants?  
- What share of humanitarian jobs require field deployment?  
- Which organisations offer early-career opportunities?  
- How many positions are linked to EU-funded programmes (explicit only)?  
- Which functions are most frequently recruited across INGOs?  
- What share of jobs require international travel?  

That is a candidate **data asset** beyond ordinary job aggregation. Treat as post-classification product work, not a launch blocker.

---

## 7. Recommended implementation priority (when unparked)

| Priority | Feature | Value |
| ---: | --- | --- |
| 1 | Employment Type (existing taxonomy, improved; optional Permanent) | Essential |
| 2 | Opportunity Format | Very high (signature) |
| 3 | Duration Signals | Very high |
| 4 | Work Environment | High |
| 5 | Funding Context | High |
| 6 | Broader Opportunity Characteristics / tags | High |

**Architectural rule:** independent columns or structured fields — one Employment Type, many Formats, many Characteristics.

---

## 8. When to unpark (recommended gates)

Start only when **all** of the following hold (adjust with the user at the time):

1. User explicitly asks to investigate or plan this work.  
2. Open-job / description volume is considerably larger than at recording (more sources, higher description fill — UNICEF/Workday description tracks advance the corpus).  
3. A read-only language survey of real AidJobs descriptions proposes a taxonomy grounded in observed wording (not only the illustrative tables above).  
4. Contract / Package D UX for unspecified Employment Type is settled or explicitly scoped together with this work.  
5. Honesty rules (Explicit / Inferred / Unknown; no format→contract leakage; funding only when explicit) are written into an approved build plan.

Until then: **no code, no schema migration, no LLM classification rollout, no public Format facet.**

---

## 9. Out of scope until unparked

- Expanding Employment Type into dozens of buckets to cover “Not stated”.  
- Inferring Permanent / Fixed-term from Opportunity Format or duration alone.  
- Funding tags from organisation-level grant portfolios without advert text.  
- Replacing sector / role / remote detectors already in progress.  
- Changing growth-plan section 7 order without the user’s decision.

---

## 10. Cross-links

- `docs/architecture/contract-coverage-plan.md` — honest Employment Type harvest; Permanent / soft Staff deferred.  
- `docs/architecture/public-filter-consistency-plan.md` — Package D/E Not stated / Any UX.  
- `docs/architecture/growth-and-seo-plan.md` — section 10 later decisions.  
- `docs/architecture/progress-ledger.md` — Later pointer.  
- Contract §5 — taxonomy lists in code; amend when new dimensions are approved for build.
