# Public filter consistency — audit and fix plan

**Status:** **Approved by the user, 2 December 2026** (“approve all”: D1–D4). **Same day:** user rejected dual Remote counts; **D2 reshaped** to **one Remote number** (modality only; Country has no Remote). **Package A Done** (PR #295, `67e5bdd`). **2 December 2026 (evening):** user approved **Package R** (full-JD remote + centralised at save) ahead of B–E — see §5 Package R. Branch `ux/filter-remote-integrity-package-r`. Come back only for merge approval (named head), the optional backfill **apply** step, or if a later package’s plan must change.

**Place in the order:** Public site quality after go-live (growth plan section 7 / UX track). Does **not** override `aidjobs-migration-contract.md` or `crawler-completion-plan.md`. Aligns with `public-ux-direction.md` (title-fact filters; Sector without “not stated”; Country location-scope buckets). Complements `sector-coverage-plan.md` (Package 2 already removed Sector “not stated”).

**Related code:** `apps/frontend/components/site/PublicSite.tsx` (side menu facets, pills, list/detail); `apps/frontend/lib/site/jobs.ts` (`classifyLocationScope`, remote helpers, deadlines); `apps/frontend/lib/site/facts.ts` (wire shape); `apps/backend/app/title_facts.py` (server facts).

**Evidence baseline (Verified, live `https://www.aidjobs.co`, 2 December 2026):** 1,280 open roles from `/api/search/query` (paged, complete). Counts below are from that snapshot; re-measure before each fix’s live check.

---

## 1. Why this plan exists

The public side menu and the main-panel pills sometimes measure the **same seeker idea with two different signals**, so counts disagree and the list contradicts a selected filter. The user noticed Remote first (Work style **132** vs Country **18**). A full pass found the same class of problem elsewhere, plus count-perception issues where one control’s option counts cannot add up to the open-roles total.

This document is the handover: findings, what is already consistent, recommended fix order, and decisions (now decided).

---

## 2. Map of controls (what exists where)

| Surface | Controls |
| --- | --- |
| Desktop side menu | All jobs, Saved; then title-fact sections: **Contract**, **Level**, **Open to**, **Work style**, **Advert language** |
| Phone drawer | Refine → **Filters** sheet (same five facets as chips) |
| Main panel pills | **Sector**, **Organisation**, **Country**, **Deadline** |
| Other counts | Heading “N open roles” (filtered); Closing-in-10-days switch; side-menu All jobs count (unfiltered total) |

Multi-select within a facet/pill is OR; across facets/pills is AND. Facet option counts are computed with that facet skipped so other filters still apply (`matches(j, skip)`).

---

## 3. Live baseline counts (2 December 2026)

### 3.1 Side-menu title facts

| Section | Choices (count) |
| --- | --- |
| Contract | Fixed term 146 · Consultancies 143 · Internships 88 · Temporary 70 · Fellowships 1 · **Not stated 832** |
| Level | Entry 108 · Mid-career 58 · Senior 142 · Leadership 88 · Support staff 23 · **Not stated 861** |
| Open to | Nationals of the country 101 · International candidates 60 · **Not stated 1,119** |
| Work style | Remote or home-based **132** · **Not stated 1,148** |
| Advert language | English **1,266** · French 11 · Spanish 3 *(no Not stated)* |

Info tips still say: “Today mostly UNICEF titles carry this…” — outdated with 39 live sources (Package D/E copy).

### 3.2 Country pill specials (sum with countries = 1,280)

Remote **18** · Global / Roster **76** · Other places **44** · Country not listed **3** · plus ISO countries. **Bucket sum matches open jobs.**

### 3.3 Deadline (consistent)

Soon **607** · 11–30 days **178** · >30 **98** · Rolling **23** · No deadline **374**. Sum **1,280**. Closing switch **607** = Deadline “within 10 days” **607**.

### 3.4 Sector pill

Every open job has ≥1 sector (Package 2). Option counts **sum to 2,228** (~1.74× jobs) because **948** jobs carry more than one sector. List row shows only `sectors[0]`.

### 3.5 Organisation

39 raw names, 39 display names after parenthesis stripping — **no collisions**.

---

## 4. Findings (severity order)

### F1 — Remote: two definitions (highest) — Package A

| Control | Signal | Live count |
| --- | --- | ---: |
| Work style “Remote or home-based” | `facts.remote === true` | **132** |
| Country “Remote” | `locationScope === 'remote'` (requires **no** `country_iso`) | **18** |
| Stored flag | `is_remote === true` | **62** |

- Overlap of Work style ∩ Country Remote = **18**.
- **114** jobs are `facts.remote` **and** have a country ISO → Country classifies them as that country; list showed **flag + country** only; detail could still show a Remote fact chip.
- Root cause: `classifyLocationScope` returns `'country'` whenever `iso` is set; Work style read only `facts.remote`.

### F2 — Advert language defaults to English — Package B

Unknown → English; no unknown bucket; **98.9%** English at baseline (2 Dec); re-measure 3 Dec before build: **1,407** open, facet **English 1,393 · French 11 · Spanish 3** (Verified UI + API). Live false-English includes Spanish (`Especialista…`, `Consultor/a…`, `Oficial de…`) and French (`Représentant.e…`, `Spécialiste…`, `Responsable de Recherche…`) titles the heuristic missed.

### F3 — Sector option counts vs job counts — Package C

Assignment sum **2,228** vs **1,280** jobs. Filtering correct; numbers look inflated.

### F4 — “Not stated” as a selectable facet value — Package D

Direction wants clear/Any; live UI still offers Not stated for Contract, Level, Open to, Work style.

### F5 — Contract title vs stored override — Package E

**4** jobs titled Consultant… with `facts.contract === 'Fixed term'`.

### F6 — Level ↔ Contract coupling — note only

Internship/Fellowship force Entry; redundant dual select.

### F7 — Outdated copy and small UI nits — Package D/E

`FACTS_HINT` UNICEF-only; shared Internship/Fellowship icon; All jobs vs filtered heading.

### F8 — Already consistent (do not “fix”)

Deadline + Closing; Country bucket sum; Organisation; Open to nationals always with country; rolling vs deadline; old wire fields unused in public filters.

---

## 5. Fix order (approved)

### Package A — Single Remote — **Done** (PR #295, `67e5bdd`)

**Decided (D2, then reshaped 2 December 2026):** **One Remote number** = work modality (`isRemoteModality`). Country is place only.

1. **Remove** Country pill Remote (and `locationScope: 'remote'`). Pure-remote place text folds into **Country not listed** (`unlisted`); roster titles still **Global / Roster**.
2. Work style: sole Remote filter — `isRemoteModality` (`is_remote` ∨ `facts.remote`); label **Remote or home-based**. Baseline count **132**.
3. List + detail + Closing soon + similar: `PlaceMark` shows place **and** Remote when modality applies (Remote alone when no place).
4. Hints: Country = place; Work style = the site’s one Remote count.
5. Helpers: `isRemoteModality`, `WORK_STYLE_REMOTE_LABEL`, `REMOTE_PLACE_MARK`.

**Live check (Verified, 2 December 2026):** one Remote only; Country has no Remote row; option counts sum to open roles.

### Package R — Remote integrity (full-JD + centralised at save) — **in this pull request** (approved 2 December 2026)

**Why (Verified same day after A):** Work style Remote swung ~133 → ~105 while open jobs rose. Root cause: public Remote depended on a **warm** in-memory title-facts cache (description prefix → `facts.remote`). Cold miss = **title-only** and `attach_facts` did not pass row `is_remote`. Homepage ISR (`revalidate = 600`) freezes that weak snapshot because the client does not refetch when `initialJobs` is present. Stored `is_remote` (~64) lagged text evidence. Credibility risk: the filter number moves without the catalogue changing.

**Product rules (user, 2 December 2026):**

1. Catch remote / home-based **anywhere in the job description**, not only the title or a 500-character prefix.
2. **Centralise** so every **future** job is covered automatically (one detector, one save path).
3. Prefer **precision** over recall: hardship prose (“remote area / communities / field sites”, remote sensing) must not mark modality; false office→remote hurts trust more than a miss.
4. Keep **one** public Remote (Package A). Do not revive Country Remote. Do not use LLMs for modality.

**Architecture**

| Layer | Role |
| --- | --- |
| `contracts/remote_modality.py` | **Single detector:** title + location text + **full** description (HTML stripped) → modality evidence. Shared regexes; hardship guards. |
| `persist_candidate` | **Single write gate** (all crawlers already save only here): OR `is_remote = True` when the detector finds evidence; **never clears** True → False. |
| Title-facts | `facts.remote` uses the **same** detector for description (full text for remote only; other precision gaps stay on the 500-char prefix). Rebuild and miss path both apply row `is_remote`. |
| Cache | Acceleration only — not the source of truth for public Remote. |
| Homepage | Soft-revalidate: with `initialJobs`, still refresh once in the background without wiping the UI. |
| Backfill | `scripts/backfill_remote_modality.py` (mirror locations harness): default dry-run as `aidjobs_readonly`; `--apply` only after explicit user approval + `pg_dump`. |

**Build steps (this PR)**

1. Add `contracts/remote_modality.py` + unit tests (positives deep in JD; “remote area” / sensing negatives; OR-true; no clear).
2. Call `apply_remote_modality` in `persist_candidate` **before** `upsert` so updates are detected.
3. Point `title_facts` description-remote fill at the shared detector (full JD); keep grade/contract/duration/open-to on the 500-char prefix.
4. `attach_facts` / `facts_for_row` miss path: pass `is_remote`, `contract_type`, `advert_language` from the search row (no extra description query).
5. `PublicSite`: soft-revalidate when `initialJobs` is present.
6. Add dry-run backfill script; **do not apply** in this PR.
7. Hint copy: Work style says advert/listing data, not “title only”.
8. Docs: this section; ledger “building”; Package A Done line.

**Out of the Package R merge PR (separate approvals):** production `--apply` backfill; writing `work_modality` column; Package D Not stated removal (still after C unless bundled later); Packages B/C/E.

### Package R+ — Remote discoverability shortcut — **Done** (PR #304, `c67bcd8`)

**Decided:** no Country Remote place bucket. Country panel shortcut (just below Global / Roster) toggles the **same** Work style modality filter — not a second definition.

### Package R-hybrid — boilerplate harden + Remote/home-based/hybrid — **Done** (PR #306, `dcd5dcf`; head `835c2a2`)

**Decided:** one Work style bucket includes **remote, home-based, and hybrid** (home-based never dropped). Honest chips/place marks: Remote, Home-based, Hybrid, or joins. Detector masks benefits boilerplate (“Flexible working: Remote and hybrid…”, “connecting remotely from your home”). Then re-dry-run; **`--apply` only after a separate approval + `pg_dump`**.

**Dry-run before harden (Verified 3 December 2026):** 1,291 active; 72 already; 127 would set — many FP from boilerplate.

**Re-dry-run after harden (Verified 3 December 2026):** 1,296 active; 72 already; **179 would set**. Shop Assistant → no longer hit. New hits include real cues (e.g. British Council “Work syle: Hybrid”). Count rose mainly from intentional hybrid inclusion.

**Apply (Verified 3 December 2026):** after Render Live on `dcd5dcf` and named approval: `pg_dump` of `jobs`; dry-run **177** would-set / 75 already (crawl drift); `--apply` as `aidjobs_app` **177** updates; post dry-run **0** would-set / already **252**. Vault `AIDJOBS_APP_DB_URL` removed.

**Acceptance**

- Boilerplate shop/trainer samples no longer set modality; home-based and hybrid role cues still do.
- Filter/shortcut label covers all three; chips use `facts.modality`.
- Re-dry-run recorded; production `--apply` completed after separate approval.

### Package B — Advert language honesty — **Done** (PR #315, `ae32417`; head `1811bb9`)

**Problem (re-Verified 3 December 2026):** `_language_of` / client `languageOf` default unknown → **English**, so the facet shows ~99% English and hides the unknown mass. Stored `advert_language` already overrides when mapped; silence still invents English. Spanish/French titles without today’s cue lists are labelled English.

**UX choice (recommend):** `language: null` on the wire for unknown. **Omit “Not stated”** on the Advert language facet (same pattern as Work style D-slice): show only positive languages with honest counts; leave the facet unselected for any language including unknown. Do **not** add a huge Not stated row when unknown is the majority. Detail chips: show only when language is a known non-English value (unchanged intent). Rejected: defaulting weak titles to English; Rejected: a selectable Not stated majority row.

**English:** only from mapped stored `advert_language` (or a future high-precision cue). Do **not** invent English from silence or from “looks like an English job title”. English facet count will fall sharply until more rows carry stored language — honesty first; full catalogue remains available with no language pick.

**Detection:**
1. Prefer `map_advert_language(stored)` when it maps.
2. Else title cues: Portuguese → Spanish → French on **strong** tokens; else **null**.
3. Tighten/expand Spanish (drop lone `para`/`del`; add `especialista`, `consultor/a`, `oficial de`, `técnico/a`, `investigación`, …) and French (`spécialiste`, `représentant`, `responsable`, `basé.e`, `consultant(e)`, …) with regression tests from the live false-English set.
4. Parity: backend `title_facts.py`, frontend `facts.ts` (`Language | null`, `EMPTY_FACTS`, `parseFacts`, `languageOf`), `PublicSite` facetValue + omitNone + chip/`hasFacts` null-guards.

**Acceptance**
- Unknown titles → `language: null`; never counted as English.
- Live false-English samples in tests → Spanish or French as appropriate.
- Facet: no Not stated; English/French/Spanish/Portuguese counts are honest; unselected = any.
- Stored `en`/`fr`/… still wins when mapped.
- No crawl, DB write, or reindex.

**Tests:** backend `test_title_facts.py` (null default; ES/FR regressions; stored override); frontend `siteFacts.test.ts` (parseFacts null; factsOf parity).

**Out of scope:** Packages C/D/E; crawls; DB backfill of `advert_language`; modality/remote.

### Package C — Sector count semantics — after B

**Decided (D3):** Hint-only first on the Sector sheet.

### Package D-slice — Work style drop “Not stated” — **Done** (PR #312, `2b91adf`)

**Decided:** after Package R-hybrid, finish Work style first. Remove the selectable **Not stated** under Work style only; keep one positive option (**Remote / home-based / hybrid**); unselected = any work style. Contract / Level / Open to stay for full Package D after C.

**Live check (Verified, 3 December 2026):** Filters → Work style shows only **Remote / home-based / hybrid 265**; no Not stated.

### Package D — Title-fact “Any” instead of “Not stated” — after C (Work style already Done in D-slice)

**Decided (D4):** Short amendment note in `public-ux-direction.md` when D ships (presentation under existing UX-08 title-fact scope). Work style Not stated already removed in the D-slice.

### Package E — Small consistency tidy — with D or after

Contract tooltip for title/override clash; Fellowship icon; optional All jobs label.

---

## 6. What not to do

- Do not crawl production, write jobs, or reindex for these packages unless a named data step is approved.
- Do not run `backfill_remote_modality.py --apply` without a separate user approval and a verified `pg_dump` of `jobs`.
- Do not merge “Not stated” back into Sector.
- Do not use old `international_eligible` / `level_norm` / `mission_tags` in the public UI.
- Do not force Country Remote to equal Work style Remote by clearing `country_iso` on remote-with-travel jobs.
- Do not clear stored `is_remote=True` when a later listing or silent re-crawl omits the cue (`apply_remote_modality` drops non-True keys so upsert cannot overwrite True → False).
- Do not add a second remote detector outside `contracts/remote_modality.py` (pre-existing `countries.py` location remote cues remain until a later alignment step; they only OR True).

---

## 7. Working method

1. Re-fetch live open-job totals before each package’s live check.
2. Branch + PR per package (E may bundle with D).
3. Tests: frontend unit tests for classifiers/rendering; backend title-fact tests when `title_facts.py` changes.
4. Live check after merge; record in §9.
5. Update `progress-ledger.md` Done line.

---

## 8. Decisions (approved 2 December 2026)

| # | Decision | Outcome |
| --- | --- | --- |
| D1 | Sequence A→E vs Package A only | **Approve sequence A→E**; build starts with A |
| D2 | Remote product rule | First: coexist. **Reshaped same day:** **one Remote** (modality); no Country Remote |
| D3 | Sector counts | **Hint-only** first |
| D4 | Direction note when dropping Not stated | **Yes**, when Package D ships |
| D5 | Package R (2 December 2026 evening) | **Approve:** full-JD remote + centralised at save; sequence **A → R → B → C → D → E** |

---

## 9. Records

### 9.1 Investigation, 2 December 2026 (Verified)

- Live site `www.aidjobs.co`; 1,280 open roles; API `/api/search/query` complete.
- Work style remote 132 vs Country remote 18 vs `is_remote` 62; 114 remote facts with ISO.
- Deadline / Closing 607 aligned; Country bucket sum 1,280; Sector assignment sum 2,228; language English 1,266.
- No code change in the investigation.

### 9.2 Approval, 2 December 2026

- User: “approve all” → D1–D4 as recommended; plan covers building A→E.

### 9.3 Package A — single-Remote reshape — Done

- User: “yes… reshape Package A… single-Remote design” (2 December 2026).
- PR #295 merged as `67e5bdd`: remove Country Remote; `classifyLocationScope` no longer emits `remote`; remote-only place → `unlisted`; one Work style Remote via `isRemoteModality`; PlaceMark shows place + Remote.
- Live check: Work style Remote only; Country option sum = open roles.

### 9.4 Package R — approval and build start (2 December 2026)

- User required full-JD remote, centralised so future jobs are not left out; approved “Package R (full-JD + centralised at save)”.
- Branch `ux/filter-remote-integrity-package-r`. Plan in §5 Package R. Backfill `--apply` still needs a separate approval after dry-run.

### 9.5 Package D-slice Done + Package B build start (3 December 2026)

- PR #312 merged as `2b91adf`. Live Work style: only Remote/home-based/hybrid **265** (no Not stated).
- Package B baseline (Verified, same day, before code): open **1,407**; Advert language English **1,393** · French **11** · Spanish **3**; many Spanish/French titles still labelled English.
- Package B building on `ux/filter-advert-language-honesty`: `language: null` when cues are weak; omit Not stated on the language facet; tighten ES/FR cues; English only from mapped stored `advert_language`.

### 9.6 Package B Done — live check (3 December 2026)

- PR #315 merged as `ae32417` (approved head `1811bb9569a69df1b619b6353dfaabb2fe0d9e70`).
- Live API (Verified): open **1,408**; language null **1,216** · English **144** · French **24** · Spanish **24** (English only where stored `advert_language` maps; no invent-from-silence).
- Live UI facet (Verified after soft-revalidate): English **144** · French **24** · Spanish **24**; no Advert language Not stated; Work style still Remote/home-based/hybrid only.
