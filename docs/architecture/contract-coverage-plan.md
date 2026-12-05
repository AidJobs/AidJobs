# Contract coverage plan

**Status:** **Done**, 5 December 2026 (PR #352, `a0389d6`; Render Live confirmed; live-checked). Plan drafted 4 December 2026; **Approved to build** the same day (rules as written).  
**Place:** Public filter quality (alongside `public-filter-consistency-plan.md`). Does **not** override the migration contract or crawler plan.  
**Sequence (user, 4 December 2026):** investigate (Done) → **this plan** → code → live check → **then** Package D (drop selectable Not stated) → Package E.

## 1. Why this exists

Contract filter “Not stated” is large (~60% of open jobs). Unlike Advert language (every advert is written in some language), many titles never state employment type. The question was whether AidJobs still leaves honest signal on the table.

**Verdict of the investigation:** we already do the sensible explicit path (title → description prefix → mapped employer `contract_type`). The remaining mass is mostly “never said,” plus a real harvest gap: **employer text we store but refuse to map**, and **labeled phrases deeper in the JD** than the 500-character prefix. Forcing every job into Fixed term / Consultancy would invent facts seekers rely on.

## 2. Evidence (Verified, 4 December 2026)

Read-only as `aidjobs_readonly` (`transaction_read_only=on`). Open = `status=active`, `deleted_at` null, deadline null or ≥ `CURRENT_DATE`. Facts recomputed with `facts_of(title, description_head, contract_type=stored)` (same cascade as production).

| Measure | Count |
| --- | ---: |
| Open jobs | **1,520** |
| `facts.contract` set | **622** (Internship 118 · Fixed term 208 · Temporary 75 · Consultancy 221 · Fellowship 0) |
| `facts.contract` null (“Not stated”) | **898** |
| Stored `contract_type` empty | **955** |
| Stored `contract_type` nonempty | **565** (mapped today **288** · unmapped **277**) |

### 2.1 Why the 898 are null (exclusive buckets)

| Bucket | Count | Meaning |
| --- | ---: | --- |
| No title cue + no mapped stored type | **508** | Advert / ATS does not give a mappable type |
| Stored type present but **unmapped** | **237** | Harvestable with careful map rules |
| No description text at all | **153** | Empty JD (Nature / WRI / UNICEF-class); stays on description-capture track |

Among nulls, **0** had a title matching today’s contract title cues (not a language-style miss on the title).

### 2.2 Top unmapped stored values (among nonempty)

| Stored value (normalised examples) | ~Count | Map in this plan? |
| --- | ---: | --- |
| `Full-time` / `Full-Time` / `FULL_TIME` / `Regular, Full-time` / BambooHR “Regular or Limited Full-Time…” | **~183** | **No** — hours, not contract family |
| `Contract` / `CONTRACT` (bare) | **16** | **No** — too vague |
| `Other` / `OTHER` | **20** | **No** |
| `CONTRACTOR` / `freelance` | **~8** | **Yes → Consultancy** |
| `Max term contract` / `Limited Term,*` / `FTC…` | **~20** | **Yes → Temporary** (limited / max-term / FTC) |
| `Indefinite` / `Indefinite Contract…` / `Indefinite.` | **~9** | **No in v1** — not Fixed term; no open-ended bucket yet |
| `Hourly Paid` / part-time-only strings | few | **No** |

### 2.3 Deeper description (after char 500)

Loose “this is a…” scans false-fire (`This is a builder role…`). Useful signal looks like labeled fields and appointment phrases, e.g. British Council `Contract type: Indefinite`, Evidence Action `one year fixed-term employment`. Rough upper bound from a careful labeled/loose pass: **tens to low hundreds**, not the full 508. Re-measure with the final regex suite in the code PR dry-run.

### 2.4 Orgs (null vs stated) — context only

Null-heavy: United Nations, Nature Conservancy, British Council, IITA, Evidence Action, IMPACT, Plan, …  
Stated-heavy: UNICEF (title cues), large share of United Nations, British Red Cross, EBRD, …

Empty-JD orgs remain ordered under the description-fill track (UNICEF → Workday Nature/WRI → partials); this plan does **not** re-crawl.

## 3. Product rules (recommended; approve with this plan)

| ID | Rule |
| --- | --- |
| P1 | Prefer **explicit** employer or advert language over inference from job title alone (`Programme Officer` ≠ Fixed term). |
| P2 | **Never** map bare Full-time / FULL_TIME / Regular Full-time → Fixed term (or any of the five buckets). |
| P3 | Keep the five public buckets: Consultancy, Fixed term, Temporary, Internship, Fellowship. No sixth bucket in this build. |
| P4 | Soft “Staff (type not stated)” / open-ended permanent bucket = **out of this build** (follow-on product decision). |
| P5 | Stored `contract_type` override still wins when it **maps**; unmapped leaves title/description result (unchanged precedence). |
| P6 | No LLM; no org-level default (“all X jobs are Fixed term”). |
| P7 | Read-time only: improve `map_contract_type` + description scan in `title_facts`. **No** jobs-table backfill of a new column; no crawl. |
| P8 | Package D (hide selectable Not stated) ships **after** this coverage build’s live check, so seekers see better positive counts first. |

## 4. Build (one code PR unless review splits it)

### 4.1 Careful stored-map expansion

In `apps/backend/app/title_facts.py` `_CONTRACT_TYPE_MAP` (order matters — keep intern/fellow/consult before staff words):

**Add (high confidence):**

- Consultancy: `\bcontractors?\b`, `\bfreelance\b` (in addition to existing `consult…`).
- Temporary: `\bmax[\s-]?term\b`, `\blimited[\s-]?term\b`, `\bFTC\b` (fixed-term contract abbreviation when not already caught by fixed-term).

**Do not add:** Full-time / FULL_TIME / Regular*; bare `Contract`; Other; Indefinite / permanent-as-stored alone; Hourly Paid.

**Tests:** table-driven cases for every new pattern; negatives for Full-time, International…, Internal candidate; Intern still wins over Consultant when both appear (existing rule).

### 4.2 Labeled / high-precision full-description scan

Today `_fill_precision_gaps` only runs `_contract_of_description` on the **first 500** characters.

Change (when title + mapped stored still empty):

1. Keep the existing prefix pass.
2. Add a **labeled** pass over the **full** description (cap e.g. 8–12k chars for cost, same as other readers’ practical bound): only patterns that name the field or appointment, for example:
   - `(?i)(?:type of contract|contract type|employment type|contractual arrangement|appointment type)\s*[:\-–]\s*([^\n\r.]{0,80})` then map the capture with `map_contract_type` / small allowlist.
   - Explicit appointment phrases already safe in `_contract_of_description` style: `fixed[- ]term appointment`, `temporary appointment`, `consultancy contract`, `this is a (?:fixed[- ]term|temporary) (?:appointment|contract|employment)`.
3. **Do not** treat bare `This is a … role` as a contract cue.
4. Optionally run existing `_contract_of_description` on the **remainder** after 500 **only** for the appointment-cue branch (already requires appointment/contract wording for permanent/temporary) — not a free-text “permanent” hunt.

Frontend `facts.ts` `contractOf` stays title-parity for tests; public site uses server facts (unchanged).

### 4.3 Read-only census helper (optional in same PR)

Small script under `apps/backend/scripts/` (dry-run only, `AIDJOBS_READONLY_DB_URL`): histogram before/after the new rules on open jobs; print counts of newly labeled rows by source org. Not required for merge if unit tests cover the patterns; useful for the live-check record.

### 4.4 Docs in the code PR

- Mark this plan **Building** / then **Done** in a records follow-up if preferred; minimum: ledger Last verified + Done row after live check.
- Point `public-filter-consistency-plan.md` Next line: Contract coverage Done → Package D→E.
- Short note in `public-ux-direction.md` only if filter copy changes (not required for map/JD-only).

## 5. Out of scope (recorded)

| Item | Why later / never |
| --- | --- |
| Map Full-time → Fixed term | Invents contract family from hours |
| Sixth bucket (Open-ended / permanent) or soft Staff chip | Product design; can revisit after Package D |
| Opportunity Intelligence (Format, duration, characteristics; multi-layer model) | **Parked** — user direction 5 December 2026; start only when volume is large and the user unparks. See `opportunity-intelligence-plan.md` |
| LLM / embedding classifiers | Honesty + cost; not needed for labeled harvest (revisit only under Opportunity Intelligence if approved) |
| Org priors | Wrong too often across UN agencies |
| Persisting inferred contract on `jobs` | Title-facts remain derived; stored column stays employer text |
| Description capture / UNICEF / Workday re-crawl | Separate crawler track already ordered |
| Package D / E UI | After this live check |
| Changing Level / Open to detectors | Separate; same “Not stated” shape but not this plan |

## 6. Order of operations

1. User approves **this plan** (rules P1–P8 + build §4).  
2. Branch + code PR (map + labeled JD + tests [+ optional census script]). Independent review; user names head and approves merge.  
3. Confirm frontend Live (Auto-Deploy) / no backend Render dependency if only `title_facts` on API hosts — backend **does** need Live for search facts. User confirms **Render Live** on the merge tip.  
4. Live check: Contract facet counts move in the expected direction; spot-check samples (contractor → Consultancy; Limited Term → Temporary; Full-time still null; labeled `Contract type:` rows).  
5. Records PR: probe figures + Done; Alongside → Package D.  
6. Then Package D when the user approves.

## 7. Safeguards

- No production crawl; no `--apply` backfill; no Meilisearch reindex.  
- Never print secrets; readonly via `scripts/with-readonly-db.ps1`.  
- Never stage forbidden diagnose / link-heuristics files.  
- Do not weaken Intern word-boundary (International ≠ Internship).  
- Stored override still cannot map Full-time after this PR.

## 8. Acceptance

- Unit tests green for new maps and labeled phrases; Full-time fixtures stay null.  
- After Live: open-job Contract null count **falls** vs the 898 baseline (expect on the order of **~50–250** newly labeled from map + labeled JD combined; re-measure and record exact).  
- Zero new labels from bare Full-time alone.  
- Package D still required to remove selectable Not stated; this plan does not hide it.

## 9. Decisions for the user

Approve this plan as written (recommended), which locks P1–P8 and §4.

Only ask if you disagree with a rule — especially **P2** (no Full-time map) or **P3/P4** (no sixth / soft Staff bucket in this build). Recommendation: keep P2–P4 as written.

## 10. Live check (Verified, 5 December 2026)

- Merged PR #352 at approved head `dfce846` as `a0389d6`. User confirmed Render Live on `a0389d6`.
- Public `/api/search/query` after title-facts cache warm: open **1,533** · Contract null **735** (baseline **898**; **−163**) · Consultancy **320** · Fixed term **240** · Internship **126** · Temporary **102** · Fellowship **10**.
- First public read immediately after deploy showed a colder cache (null ~1,072); re-measure matched the read-only `facts_of` recompute.
- Spot-checks: `CONTRACTOR` / `freelance` → Consultancy; Limited / Max term / `FTC` → Temporary; bare Full-time / `FULL_TIME` still null (P2).
- Selectable Not stated remains until Package D.
