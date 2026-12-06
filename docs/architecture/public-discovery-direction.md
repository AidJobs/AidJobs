# Public discovery — composer, slim menu, Recent

**Status:** **Plan approved by the user, 5 December 2026.** Approving the plan covers building it, review, and fixes; merge still needs a named head commit. **PR 1 Done** (PR #366 + desktop facets restore PR #367). **PR 2 Done** (PR #369 + nested-picker polish PR #384). **Composer multi-filter chips Building** (7 December 2026): stay on `/`; stack removable chips (AND across kinds); `@contract`; no composer navigate (user approved).

**Product reason (contract rule 15):** the side menu became a crowded catalogue (org / country / hub / sector / function / role) plus duplicate title-fact filters. Humans need search-first discovery (Perplexity / Cursor-style); SEO landings stay as URLs. This amends `public-ux-direction.md` where it disagrees.

**Related:** UX-25 landings already exist as separate pages; **landing page redesign is later**. UX-11 (server search) stays a separate step. Package E / crawler work stay out of this step.

---

## 1. Locked decisions (5 December 2026)

### 1.1 Side menu (slim)

| In | Out |
| --- | --- |
| Brand / logo | Closing soon (already on main panel + day strip) |
| All jobs | Catalogue sections: Organisations, Countries, Hubs, Sector, Function, Role |
| Saved (with count) | |
| Settings / accessibility | |
| **Desktop only:** Contract, Level, Open to, Work style, Advert language (individual sections, as before) | |

Desktop expanded menu also shows **Recent** (below, when PR 3 ships). Collapsed icon rail: Brand · All jobs · Saved · settings · facet section icons — **no** Recent.

**Amended 5 December 2026 (evening):** user restored desktop title-fact sections in the rail; they do **not** stay Filters-sheet-only on desktop. Phone still uses the Filters sheet (no title-fact lists in the drawer).

### 1.2 Filters — pills + phone sheet

- **Pills** stay with the composer on the main panel: Organisation · Country · Deadline · Sector; **Filters** pill is **phone-only** (`lg:hidden`) and opens Contract / Level / Open to / Work style / Advert language.
- **Desktop:** those five facets live in the **side menu** (individual sections), not duplicated as a Filters pill.
- Composer does **not** replace hard filters; it replaces **menu catalogues**.

### 1.3 Composer (centre of discovery)

- **Location:** today’s search slot — phone **bottom bar**; desktop **top of the job-list column**.
- **Grows in height while typing** so the full query stays visible (multi-line expand). Phone grows upward; desktop grows downward. Suggestions / `@` panels sit with the expanded composer, not clipped inside a one-line field.
- Empty state: **3–4 starter chips** with live counts only (never empty).
- While typing: **grouped suggestions** with counts — Countries · Organisations · Roles · Functions · Sectors · Hubs · Contract · title words. Pick → **add a removable chip on `/`** (never leave the home list). Landing URLs stay for sitemap/shares/SEO; the composer does **not** open them.
- **Multi-filter chips (amended 7 December 2026):** stacked constraints are **AND across kinds**, **OR within a kind**. Each chip shows its label + X; Clear removes all chips and the filter state they drove. Free text in the field still narrows via `matchesText`. Typing `@` again adds another chip.
- **`@` pickers ship in this step (not later):** `@org`, `@country`, `@role`, `@hub`, `@sector`, `@function`, and **`@contract`** open a **searchable short picker** (type-to-filter + counts), never a full undumped catalogue in the menu.
- Honesty: suggestions only from real open jobs / title facts. **No** Trinity-style invented categories. **No** LLM required for this step (optional “describe a search → plan” is later).

### 1.4 Recent (required)

- Expanded side menu: **Recent** — last **10** activities on **this device** (same storage idea as Saved; no account).
- Counts as activity: (1) opened a landing, (2) opened a job (panel or leaf), (3) applied a search/filter set from the composer (one row for the committed query/chips — not every keystroke).
- Skip: raw reloads, theme toggles, opening Filters without a choice.
- Newest first; max 10; duplicate of the same destination moves to the top. Empty copy: short line that places and searches will appear here.
- Each row one-tap jumps back.

### 1.5 Landings (UX-25)

- Keep current separate pages (`/org/…`, `/country/…`, etc.) as destinations from composer, `@`, Recent, sitemap, and shares.
- **Do not** redesign landing chrome in this step (no “open main UI with filter preselected” yet).

### 1.6 What this is not

- Not a chat-only product. Not removing landings. Not Cmd+K-only (phones need the visible field). Not UX-18. Not UX-11. Not Package E / crawler.

---

## 2. Build plan (approved)

**Working method:** new worktree from current `origin/main`; one PR stream below; self-review + CI + tests; preview at 390px and 1366px; live check after merge; update this file’s §3, `ux-build-plan.md` (UX-32), and the ledger.

### PR 1 — Slim menu (catalogues out; desktop facets stay) — **Done** (PR #366); **follow-on** restores desktop facets (this PR)

1. Remove **catalogue** sections from the public side menu (desktop + phone drawer).
2. **Desktop:** keep Contract / Level / Open to / Work style / Advert language as individual rail sections. **Phone:** those facets only in the Filters sheet; drawer has no facet lists (`drawerSections={[]}`).
3. Filters pill phone-only; Sector / Organisation / Country / Deadline pills unchanged on the main panel.
4. Do not refill the rail with catalogues.
5. Tests: no browse catalogues in the menu; desktop `sections={facetSections}`; phone drawer empty of facets; Filters pill `lg:hidden`.
6. Fidelity: mark differences from the demo tag as **intended** (this document).

### PR 2 — Composer + starters + grouped suggestions + `@` pickers — **Done** (PR #369 + #384); multi-chip follow-on Building

1. Upgrade the existing search field into the composer (same locations as §1.3).
2. Multi-line grow-while-typing; query text never clipped.
3. Empty-state starter chips (3–4, live counts only).
4. Typed grouped suggestions across landing kinds + title words; **picks add stacked chips on `/`** (no `location.assign` from the composer).
5. `@org` / `@country` / `@role` / `@hub` / `@sector` / `@function` / `@contract` → searchable pickers with counts.
6. No OpenRouter / Trinity path for these suggestions.
7. Unit tests for grouping, `@` token parsing, empty-count exclusion, multi-token AND/OR + clear; preview checks phone + desktop.

### PR 3 — Recent (last 10)

1. Device-local store (key under the real site’s `aidjobs.*` prefix, not demo).
2. Record the three activity types in §1.4; dedupe; cap 10.
3. Render in **expanded** menu only; collapsed rail unchanged.
4. Tests for record/dedupe/cap and that collapsed rail omits Recent.

**Order:** PR 1 → PR 2 → PR 3 (PR 3 may merge with PR 2 if small and CI stays green). Records (Done lines) ride the last code PR after live check, or the next docs PR if live check falls after merge.

### Out of scope for these PRs

- Landing page visual redesign.
- LLM interpret-search.
- Server-side search / UX-11.
- Closing-soon duplication in the menu.
- Admin menu changes.

---

## 3. Live check (after merge)

On `www.aidjobs.co` at 390px and 1366px:

1. Side menu: Brand · All jobs · Saved · settings; **desktop** also Contract / Level / Open to / Work style / Advert language; no catalogues on either.
2. Phone Filters pill → sheet has those facets; desktop has no Filters pill (rail instead).
3. Composer grows while typing; starters show; typed suggestions group; `@org` (etc.) opens searchable picker.
4. Open a landing and a job → Recent shows them (max 10) when menu expanded; collapsed rail has no Recent.
5. Existing landings still HTTP 200; Closing soon still on main panel / day strip.

---

## 4. Success

Menu no longer scrolls through countries/roles or duplicate filters; first useful discovery is in the composer within a few taps; Recent helps return visits; SEO landing URLs still work.
