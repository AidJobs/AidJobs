# Public filter consistency — audit and fix plan

**Status:** **Approved by the user, 2 December 2026** (“approve all”: D1–D4). **Same day:** user rejected dual Remote counts; **D2 reshaped** to **one Remote number** (modality only; Country has no Remote). Sequence **A→E** stands; Package A is PR #295. Come back only for merge approval (named head) or if a later package’s plan must change.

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

Unknown → English; no unknown bucket; **98.9%** English at baseline; some Spanish titles marked English.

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

### Package A — Single Remote — **building (PR #295)**

**Decided (D2, then reshaped 2 December 2026):** **One Remote number** = work modality (`isRemoteModality`). Country is place only.

1. **Remove** Country pill Remote (and `locationScope: 'remote'`). Pure-remote place text folds into **Country not listed** (`unlisted`); roster titles still **Global / Roster**.
2. Work style: sole Remote filter — `isRemoteModality` (`is_remote` ∨ `facts.remote`); label **Remote or home-based**. Baseline count **132**.
3. List + detail + Closing soon + similar: `PlaceMark` shows place **and** Remote when modality applies (Remote alone when no place).
4. Hints: Country = place; Work style = the site’s one Remote count.
5. Helpers: `isRemoteModality`, `WORK_STYLE_REMOTE_LABEL`, `REMOTE_PLACE_MARK`.

**Out of scope:** crawler `is_remote` fill rates.

**Acceptance:** Exactly one Remote control/count; Country options sum to open jobs with no Remote row; unit tests for modality+country and remote→unlisted; live check after merge.

### Package B — Advert language honesty — next after A

Null/unknown language; no inflated English; tighten cues with tests.

### Package C — Sector count semantics — after B

**Decided (D3):** Hint-only first on the Sector sheet.

### Package D — Title-fact “Any” instead of “Not stated” — after C

**Decided (D4):** Short amendment note in `public-ux-direction.md` when D ships (presentation under existing UX-08 title-fact scope).

### Package E — Small consistency tidy — with D or after

Contract tooltip for title/override clash; Fellowship icon; optional All jobs label.

---

## 6. What not to do

- Do not crawl production, write jobs, or reindex for these packages unless a named data step is approved.
- Do not merge “Not stated” back into Sector.
- Do not use old `international_eligible` / `level_norm` / `mission_tags` in the public UI.
- Do not force Country Remote to equal Work style Remote by clearing `country_iso` on remote-with-travel jobs.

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

---

## 9. Records

### 9.1 Investigation, 2 December 2026 (Verified)

- Live site `www.aidjobs.co`; 1,280 open roles; API `/api/search/query` complete.
- Work style remote 132 vs Country remote 18 vs `is_remote` 62; 114 remote facts with ISO.
- Deadline / Closing 607 aligned; Country bucket sum 1,280; Sector assignment sum 2,228; language English 1,266.
- No code change in the investigation.

### 9.2 Approval, 2 December 2026

- User: “approve all” → D1–D4 as recommended; plan covers building A→E.

### 9.3 Package A — single-Remote reshape (in progress)

- User: “yes… reshape Package A… single-Remote design” (2 December 2026).
- PR #295 / `ux/filter-consistency-package-a`: remove Country Remote; `classifyLocationScope` no longer emits `remote`; remote-only place → `unlisted`; one Work style Remote via `isRemoteModality`; PlaceMark shows place + Remote.
- Real seeker Remote number at baseline: **132**.
- Live check and Done line after merge.
