# Public filter consistency — audit and fix plan

**Status:** **Approved by the user, 2 December 2026** (“approve all”: D1–D4). **Same day:** user rejected dual Remote counts; **D2 reshaped** to **one Remote number** (modality only; Country has no Remote). **Package A Done** (PR #295, `67e5bdd`). **2 December 2026 (evening):** user approved **Package R** (full-JD remote + centralised at save) ahead of B–E — see §5 Package R. **Package B v1** shipped (PR #315) with a null-unknown model; **3 December 2026 evening:** user rejected that product shape — **Package B2** (below). **D6 approved** the same evening (“approve Package B2 to build”). **Package B2 Done** (PR #323, `ed92943`). Live language histogram Verified (0 null). **4 December 2026:** advert-language backfill **applied** (634 rows; see §9.10). **Package C Done** (PR #331, `006cf7f`; live-checked). Same-day follow-ons: filter label fix (#333); landing harden + filter arrows removed (#336). **Contract coverage Done** (PR #352, `a0389d6`; live null **735**, −163 vs 898). **Package D Contract-only Done** (PR #361, `6a77ae70`). **Package D Level Done** (PR #362, `880f4c81`; **Any level · N**; live-checked). **Package D Open to** in this PR: **International candidates** only (Work style style; drop Nationals + Not stated; deep JD phrases). **Package E Done** (PR #377, `3465b5b2`). **Later (parked):** Opportunity Intelligence (`opportunity-intelligence-plan.md`) — Format / duration / characteristics; not Package D/E scope.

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
| Desktop side menu | All open jobs, Saved; then title-fact sections: **Contract**, **Level**, **Open to**, **Work style**, **Advert language** |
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

### F2 — Advert language — Package B → **B2**

**Baseline (2 Dec):** unknown → English; **98.9%** English. **Re-measure before B v1 (3 Dec):** English **1,393** · French 11 · Spanish 3 of **1,407**; false-English FR/ES titles. **After B v1 (PR #315, Verified):** null **1,216** · English **144** · French **24** · Spanish **24** of **1,408**. **After B2 (PR #323, Verified, Live on `ed92943`):** null **0** · English **1,362** · French **45** · Spanish **33** · German **4** · Portuguese **1** of **1,445**. User (3 Dec evening): null-majority is the wrong product model — every advert is written in a language; detect from enough JD text; centralise for future jobs; support more languages; **language must never be null**.

### F3 — Sector option counts vs job counts — Package C

Assignment sum **2,228** vs **1,280** jobs. Filtering correct; numbers look inflated.

### F4 — “Not stated” as a selectable facet value — Package D

Direction wants clear/Any; live UI still offers Not stated for Contract, Level, Open to, Work style.

### F5 — Contract title vs stored override — Package E

**4** jobs titled Consultant… with `facts.contract === 'Fixed term'`.

### F6 — Level ↔ Contract coupling — **note only** (no build)

Internship/Fellowship force Entry in the classifier; picking both Contract and Level can feel redundant or conflicting. **Recorded only** — do not auto-set Level, hide Level, or couple the facet UI until a separate product decision. Confirmed still note-only by the user, 7 December 2026 (side-menu stream close-out).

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

### Package B — Advert language honesty (v1) — **shipped, product model superseded** (PR #315, `ae32417`)

Shipped null-when-unknown + tighter FR/ES title cues. Live: null **1,216** / EN **144** / FR **24** / ES **24**. **Superseded the same day** by Package B2 (user): never-null, centralised, JD-aware, more languages. Keep FR/ES cue gains; replace null default and title-only path.

### Package B2 — Central advert language (world-class) — **Done** (PR #323, `ed92943`)

**Product rules (user, 3 December 2026 evening)**

1. **Language is never null.** If text exists, it is written in a language; the public fact always names one.
2. **Read enough of the job text to know** — title first, then description (HTML stripped) in expanding windows until confidence is enough; not “title only,” and not a requirement to always scan an unbounded body when the answer is already clear.
3. **Centralise** like Package R: one detector, used at **persist** so **future** crawls are covered automatically, and at title-facts read so the public site stays consistent.
4. **More languages** than EN/FR/ES/PT — fixed public allowlist that can grow; new languages are added by extending the allowlist + detector + UI + tests (not by inventing null).
5. Prefer employer/stored `advert_language` when it maps into the allowlist; otherwise the detector.

**Why v1 was wrong:** “1,216 without language” misreads “detector had no proof” as “no language.” On an English-ambient humanitarian board, most of those ads are English; null made the filter nearly useless and is not world-class.

**Architecture (mirror Package R)**

| Layer | Role |
| --- | --- |
| `contracts/advert_language.py` | **Single detector:** title + enough description → one allowlisted language. Script cues (Arabic, Amharic/Geʽez) early; Latin lexical cues for FR/ES/PT/DE/Swahili/…; residual ambient **English**. Never returns null. |
| `persist_candidate` | **Write gate:** set `advert_language` from stored-if-mapped else detector (normalise to allowlist code/name). Future crawls covered. |
| Title-facts / public `facts.language` | Same detector; `Language` is a non-null union; `EMPTY_FACTS.language = 'English'` only as wire fallback when facts are missing entirely, not as “unknown.” |
| Cache | Acceleration only. |
| Backfill | `scripts/backfill_advert_language.py`: dry-run as `aidjobs_readonly`; `--apply` only after explicit approval + `pg_dump` of `jobs`. |
| Frontend facet | Positive languages with counts; **no Not stated**; unselected = any. Chips: non-English when not English (unchanged intent). |

**Supported languages — recommend Wave 1 in B2**

Chosen for languages **popularly used when posting jobs in this sector in Africa**, plus the board’s existing FR/ES/PT cues and common European INGO ads. EN/FR/PT/AR already cover most Africa posting; Swahili and Amharic close the main remaining gaps.

| Language | Why (Africa sector posting) |
| --- | --- |
| English | Ambient default; Anglophone Africa; most UN/INGO Africa ads |
| French | Francophone West/Central/North Africa; very common for local and regional posts |
| Portuguese | Lusophone Africa (Mozambique, Angola, Guinea-Bissau, Cabo Verde, São Tomé) |
| Arabic | North Africa, Sudan, and Arabic-using Sahel contexts; script detection early |
| Swahili | East Africa lingua franca (Kenya, Tanzania, Uganda, eastern DRC, etc.); regional ads |
| Amharic | Ethiopia hub; Geʽez script detection early |
| Spanish | Keep from B v1 (LAC + Equatorial Guinea); already live |
| German | European / German INGOs posting Africa (and other) roles |

**Wave 2 (same architecture, separate small PR when needed):** Italian, Dutch, Russian, Chinese (Simplified), Afrikaans, Somali, Hausa — add when live samples or employer feeds justify another facet row. Rejected for B2 scope: open-ended “every ISO language” in the first ship (facet noise); a vague **Other** bucket (user wants a real language, not a dustbin). If Wave 1 meets a clear non-allowlist script with no mapping yet, **add that language to the allowlist in the same PR** rather than null or Other.

**Detection order (recommend)**

1. If stored `advert_language` maps → that language.
2. Else scan **title**; if strong non-English allowlisted cues or a decisive script → that language.
3. Else scan stripped description in windows (e.g. 500 → 2 000 → 8 000 chars, stop early when confident).
4. Else **English** (ambient). Never null; never invent French/Spanish from weak tokens alone (keep B v1 precision lessons).

**Build steps (after plan approval)**

1. Add `contracts/advert_language.py` + unit tests (title-only FR/ES regressions from B v1; Arabic + Amharic script; Swahili lexical samples; English residual; stored override; progressive description).
2. Call apply helper from `persist_candidate` before upsert (alongside remote modality).
3. Point `title_facts` / frontend parity at the shared detector; restore non-null `Language`; expand allowlist in `facts.ts` + facet (Wave 1 including Swahili and Amharic).
4. Dry-run backfill script; **do not apply** in the code PR.
5. Docs: this section Done; ledger; close or supersede records PR #317 with B2 status.
6. After merge + Live: re-measure language histogram; then separate approval for `--apply` if dry-run warrants it.

**Acceptance**

- `facts.language` is always one allowlisted language (API + UI); zero nulls on open jobs after backfill apply (or immediately from detector on read even before apply).
- FR/ES live false-English set from B v1 still classify correctly; English majority returns for ambient English ads.
- New jobs get `advert_language` set on save without a second detector.
- Adding a Wave 2 language is a bounded allowlist + cues + tests change.
- No crawl in the code PR; no `--apply` without named approval + dump.

**Out of scope for B2 code PR:** Packages C/D/E; modality/remote changes; LLMs for language; inventing Country Remote.

**Sequence:** B2 before Package C (language credibility first). C→D→E unchanged after B2.

### Package C — Sector count semantics — **Done** (PR #331, `006cf7f`)

**Decided (D3):** Hint-only first on the Sector sheet.

1. Keep option counts as today (each browse label on a job increments that sector’s count; up to two labels per job).
2. Replace the Sector filter sheet intro with `SECTOR_FILTER_HINT`: explain that a job can count in more than one sector, so option totals can exceed open roles; keep “browse from the role or the organisation’s focus”.
3. No change to filter matching, backend merge, or list/detail sector display.

**Live check (Verified, 4 December 2026):** Sector sheet shows the multi-count hint; option names and counts visible (after PR #333 label fix). Filter-sheet landing chevrons removed in PR #336 (side-menu browse links kept; landings fail calmly).

### Package D-slice — Work style drop “Not stated” — **Done** (PR #312, `2b91adf`)

**Decided:** after Package R-hybrid, finish Work style first. Remove the selectable **Not stated** under Work style only; keep one positive option (**Remote / home-based / hybrid**); unselected = any work style. Contract / Level / Open to stay for full Package D after C.

**Live check (Verified, 3 December 2026):** Filters → Work style shows only **Remote / home-based / hybrid 265**; no Not stated.

### Package D — Contract / Level Done; Open to **International candidates** — **in this pull request** (Work style Done in D-slice)

**Decided (D4 + user, 5 December 2026):** clear row with matching open-job count; not renaming Not stated; one facet at a time. **Contract Done** (PR #361): **All open roles · N**. **Level Done** (PR #362): **Any level · N**. **Open to (this PR, user 5 December 2026 revised after investigate):** Work style style — one positive **International candidates** (UN P/D grade + explicit phrases, including deep JD cues such as internationally recruited / all nationalities); drop selectable **Nationals** and **Not stated**; unselected = any. Do **not** map Country Global/Roster → International. Phrase-only “International specified” rejected (investigate: ~1 explicit phrase vs ~61 grade). Work style Not stated already removed in the D-slice.

### Contract coverage — before D — **Done** (PR #352, `a0389d6`)

Honest harvest only: careful `contract_type` map expansion + labeled full-JD phrases; **never** bare Full-time → Fixed term. Live-checked 5 December 2026 (null **735**). See `docs/architecture/contract-coverage-plan.md`.

### Package E — Small consistency tidy — **Done** (PR #377, `3465b5b2`)

Contract tooltip for title/override clash; Fellowship distinct Award icon; side-menu **All open jobs** label.

---

## 6. What not to do

- Do not crawl production, write jobs, or reindex for these packages unless a named data step is approved.
- Do not run `backfill_remote_modality.py --apply` or `backfill_advert_language.py --apply` without a separate user approval and a verified `pg_dump` of `jobs`.
- Do not merge “Not stated” back into Sector.
- Do not use old `international_eligible` / `level_norm` / `mission_tags` in the public UI.
- Do not force Country Remote to equal Work style Remote by clearing `country_iso` on remote-with-travel jobs.
- Do not clear stored `is_remote=True` when a later listing or silent re-crawl omits the cue (`apply_remote_modality` drops non-True keys so upsert cannot overwrite True → False).
- Do not add a second remote detector outside `contracts/remote_modality.py` (pre-existing `countries.py` location remote cues remain until a later alignment step; they only OR True).
- Do not leave public `facts.language` null; do not add a second language detector outside `contracts/advert_language.py` once B2 ships; do not use an LLM for language ID in this package.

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
| D6 | Package B2 (3 December 2026 evening) | **Approved** (“approve Package B2 to build”): never-null language; central detector + persist; enough JD text; Wave 1 **EN/FR/ES/PT/AR/SW/AM/DE**; sequence **… → B2 → C → D → E** (B v1 shipped, model superseded) |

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

### 9.6 Package B v1 live check + product reject (3 December 2026)

- PR #315 merged as `ae32417`. Live API: null **1,216** · English **144** · French **24** · Spanish **24** of **1,408**.
- User: null-majority is wrong; every advert has a language; centralise; read enough JD; more languages; never null → **Package B2** plan (this document).

### 9.7 Package B2 plan drafted (3 December 2026)

- Plan in §5 Package B2. Open records PR #317 (B v1 Done docs) may be closed or superseded once B2 lands.
- Same evening: user asked to include languages popularly used for sector job posts in Africa → Wave 1 adds **Swahili** and **Amharic** (EN/FR/PT/AR already covered the bulk).

### 9.8 Package B2 build start (3 December 2026)

- User approved D6 (“approve Package B2 to build”).
- Building on `ux/filter-advert-language-b2`: `contracts/advert_language.py`; persist write gate; title-facts + frontend Wave 1 allowlist (never null); dry-run `scripts/backfill_advert_language.py` (no `--apply` in this PR).
- After merge + Live: re-measure Advert language histogram; separate approval for backfill `--apply` if warranted; then Package C.

### 9.9 Package B2 Done + live check (3 December 2026)

- Merged PR #323 at approved head 304dfe0 as ed92943. User confirmed Render/Vercel Live on `ed92943`.
- Live API (aidjobs-backend.onrender.com /api/search/query, paged complete): open **1,445**; Advert language English **1,362** · French **45** · Spanish **33** · German **4** · Portuguese **1**; **null 0** / missing facts **0**.
- Read-only dry-run `backfill_advert_language.py` as `aidjobs_readonly`: active **1,445**; would change **1,255** (to_en 1,198 · to_fr 28 · to_es 25 · to_de 4); already_en 178 · already_fr 5 · already_es 7. **--apply needs separate approval + pg_dump.**
- Next: Package C (or apply backfill first if approved).

### 9.10 Package B2 advert-language backfill applied (4 December 2026)

- User approved `backfill_advert_language.py --apply` (with `pg_dump`) for the stored-language fills.
- Backup: `C:\Users\DELL\aidjobs-backups\jobs-before-advert-language-backfill-20261204-150348.dump` (2,395,451 bytes; `TABLE DATA public jobs`).
- Pre-apply dry-run: active **1,402**; would_change **635** (to_en 604 · to_es 18 · to_fr 13); already en 730 / fr 18 / es 16 / de 3 (down from 1,255 after Live crawls wrote language).
- Applied as `aidjobs_app`: **634** updates (only `advert_language` + `updated_at`; active **1,401** at apply).
- Post dry-run: **0** would_change; already en **1,333** · fr **31** · es **34** · de **3**.
- `AIDJOBS_APP_DB_URL` removed from the vault. No crawl.
- Next: Package C.

### 9.11 Package C build start (4 December 2026)

- User approved Package C (“Package C when you approve. approve”).
- Building on `ux/filter-sector-count-package-c`: `SECTOR_FILTER_HINT` on the Sector sheet (D3 hint-only); no count-math change; unit test on the exported string.
- After merge: live check that Sector sheet shows the multi-count hint; then Package D.

### 9.12 Package C Done + live check + follow-ons (4 December 2026)

- Merged PR #331 at approved head `91b5004` as `006cf7f`. Live-checked: Sector sheet shows multi-count hint; names + counts present.
- Same day: PR #333 fixed UX-25 OptionList width collapse (blank Sector/Organisation/Country labels).
- Same day: PR #336 hardened landing routes (calm unavailable shell; `revalidate: 600`) and removed filter-sheet landing arrows; side-menu browse links kept.
- Next after C follow-ons: Contract coverage (Done in §9.14), then Package D.

### 9.13 Contract coverage investigation (4 December 2026)

- User approved investigate before Package D. Read-only probe: open 1,520 · null 898 · unmapped stored 237 · empty JD 153; Full-time family ~183 left unmapped on purpose.
- Plan drafted the same day; **Approved to build** 5 December 2026 (rules as written).

### 9.14 Contract coverage Done + live check (5 December 2026)

- Merged PR #352 at `dfce846` as `a0389d6`; Render Live confirmed; after cache warm, Contract null **735** (−163 vs 898).
- Next: Package D (drop Not stated on Contract / Level / Open to; All open roles · N; direction note D4).

### 9.15 Package D build start (5 December 2026)

- User approved Package D to build; locked **All open roles · N** (full matching count) as clear row, not “Open Opportunity” / not renaming Not stated.
- Merged PR #360 at `ee38c8da` as `9fbd6fe5` (had applied Contract + Level + Open to).

### 9.16 Package D Contract-only narrow (5 December 2026)

- User: do only one facet at a time; Level / Open to should not have changed yet.
- Merged PR #361 at `a85b7f46` as `6a77ae70`; keep Contract All open roles · N; restore Level / Open to Not stated.
- **Live check (Verified, 5 December 2026, production after Vercel on `6a77ae70`):** Filters → Contract **All open roles · 1524** (active), no Not stated; Level still **Not stated · 1008**; Open to still **Not stated · 1346**.
- Next: Level (separate approve), then Open to, then Package E.

### 9.17 Package D Level — Any level (5 December 2026)

- User approved Level with **Any level · N** (facet-specific clear; not All open roles on every facet; not a rename of Not stated).
- Merged PR #362 at `bcb0f5c2` as `880f4c81`; `facetSection('level', …)` omitNone + clear row labeled Any level.
- **Live check (Verified, 5 December 2026, production; user confirmed):** Filters → Level **Any level · 1524**, no Not stated; Contract still All open roles; Open to still Not stated then.
- Next: Open to (separate approve), then Package E.

### 9.18 Package D Open to — International candidates (5 December 2026)

- Investigate (read-only): open 1,526; current International **62** (61 grade-only); deep scan with old phrases **0** new International; safe extras ~8–12 (`internationally recruited`, all nationalities); phrase-only filter not viable.
- User approved revised build: International candidates + deep phrases; drop Nationals + Not stated; no Global/Roster shortcut.
- Merged PR #363 at `6277cfb2` as `87cb90b6` (live-checked: International candidates only; no Nationals / Not stated; Contract + Level unchanged).
- Next: Package E.

### 9.19 Package E — small consistency tidy (6 December 2026)

- User: “lets do package e then” after Package D Open to Done.
- Merged PR #377 at `7eed4388` as `3465b5b2`. `contractChipHint` on list meta + fact chips; Fellowship **Award** icon; side-menu **All open jobs**.
- **Live check (Verified, 6 December 2026, production on `3465b5b2`):** side menu aria **All open jobs**; Filters → Contract **All open roles · 1685**, Level **Any level · 1685**, Open to **International candidates · 70**, Fellowships **12**; no Nationals / Not stated on Open to. F6 remains note-only.
- Public filter consistency sequence **A→E complete**.

### 9.20 Side-menu stream close-out after Package E (7 December 2026)

- After Package E: rail digraphs (#388), footer stick (#385), language marks + Level icons (#390), facet hint one-liners (#392).
- User: **F6 remains note only** (no Level↔Contract coupling build); **Contract option-row icons left as they are** (optional digraph-plan follow-on declined).
- Filter consistency A→E and this side-menu tidy stream: **closed** for build. Next product UX elsewhere (e.g. UX-32 Recent).

### 9.21 Sage selection + drop filter-panel blurbs (7 December 2026)

- User: remove instructional copy atop main-panel Sector/Country filter sheets (same as side-menu blurbs); selected AJ/CT, filter pills, day tabs, and tooltips use the light sage chip (`--sage-2` / `--sage-8`) already used for org marks and “N roles”, not black ink. Search primary button stays ink.
- Build: drop `SECTOR_FILTER_HINT` and Country place/Work-style paragraphs; keep roster + Remote shortcut rows; CSS for `.aj-nav` / `.aj-pill` / `.aj-day` / `.aj-tooltip` active/tooltip surfaces; toast chip to sage; contrast test updated.
- Phone Filters one-liner (“Leave a section blank…”) kept.
