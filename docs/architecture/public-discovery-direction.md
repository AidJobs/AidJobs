# Public discovery — composer, slim menu, Recent

**Status:** **Plan approved by the user, 5 December 2026.** Approving the plan covers building it, review, and fixes; merge still needs a named head commit. **PR 1 Building** (slim menu + Filters on main panel only).

**Product reason (contract rule 15):** the side menu became a crowded catalogue (org / country / hub / sector / function / role) plus duplicate title-fact filters. Humans need search-first discovery (Perplexity / Cursor-style); SEO landings stay as URLs. This amends `public-ux-direction.md` where it disagrees.

**Related:** UX-25 landings already exist as separate pages; **landing page redesign is later**. UX-11 (server search) stays a separate step. Package E / crawler work stay out of this step.

---

## 1. Locked decisions (5 December 2026)

### 1.1 Side menu (slim)

| In | Out |
| --- | --- |
| Brand / logo | Closing soon (already on main panel + day strip) |
| All jobs | Catalogue sections: Organisations, Countries, Hubs, Sector, Function, Role |
| Saved (with count) | Title-fact filter sections: Contract, Level, Open to, Work style, Advert language |
| Settings / accessibility | |

Desktop expanded menu also shows **Recent** (below). Collapsed icon rail: Brand · All jobs · Saved · settings — **no** Recent.

### 1.2 Filters — main panel only

- **Pills** stay with the composer on the main panel: Organisation · Country · Deadline · **Filters** (and Sector if already a pill — keep current pill set; do not reintroduce pills that only lived in the rail).
- **Filters sheet** (phone and desktop the same): Contract · Level · Open to · Work style · Advert language. Desktop opens from the Filters pill — **not** from the rail.
- Composer does **not** replace hard filters; it replaces **menu catalogues**.

### 1.3 Composer (centre of discovery)

- **Location:** today’s search slot — phone **bottom bar**; desktop **top of the job-list column**.
- **Grows in height while typing** so the full query stays visible (multi-line expand). Phone grows upward; desktop grows downward. Suggestions / `@` panels sit with the expanded composer, not clipped inside a one-line field.
- Empty state: **3–4 starter chips** with live counts only (never empty).
- While typing: **grouped suggestions** with counts — Countries · Organisations · Roles · Functions · Sectors · Hubs · title words. Pick → apply chip and/or navigate to that UX-25 landing URL.
- **`@` pickers ship in this step (not later):** `@org`, `@country`, `@role`, and the other landing kinds (`@hub`, `@sector`, `@function`) open a **searchable short picker** (type-to-filter + counts), never a full undumped catalogue in the menu.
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

### PR 1 — Slim menu + Filters on main panel only

1. Remove catalogue sections and title-fact sections from the public side menu (desktop + phone drawer).
2. Ensure desktop title-fact facets exist only in the Filters sheet opened from the Filters pill (parity with phone).
3. Side menu content: Brand · All jobs · Saved · settings/accessibility.
4. Prefer desktop **collapsed icon rail** as the comfortable default width behaviour already supported; do not refill the rail.
5. Tests: menu no longer renders catalogue/title-fact section lists; Filters sheet still exposes those facets on desktop.
6. Fidelity: mark differences from the demo tag as **intended** (this document).

### PR 2 — Composer + starters + grouped suggestions + `@` pickers

1. Upgrade the existing search field into the composer (same locations as §1.3).
2. Multi-line grow-while-typing; query text never clipped.
3. Empty-state starter chips (3–4, live counts only).
4. Typed grouped suggestions across landing kinds + title words; picking a landing navigates to its URL; picking a filter-like suggestion applies the chip on `/` as today where that already exists.
5. `@org` / `@country` / `@role` / `@hub` / `@sector` / `@function` → searchable pickers with counts.
6. No OpenRouter / Trinity path for these suggestions.
7. Unit tests for grouping, `@` token parsing, empty-count exclusion; preview checks phone + desktop.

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

1. Side menu: only Brand · All jobs · Saved · settings; no catalogues; no Contract/Level/Open to/Work style/language lists.
2. Filters pill → sheet has those facets on **desktop and** phone.
3. Composer grows while typing; starters show; typed suggestions group; `@org` (etc.) opens searchable picker.
4. Open a landing and a job → Recent shows them (max 10) when menu expanded; collapsed rail has no Recent.
5. Existing landings still HTTP 200; Closing soon still on main panel / day strip.

---

## 4. Success

Menu no longer scrolls through countries/roles or duplicate filters; first useful discovery is in the composer within a few taps; Recent helps return visits; SEO landing URLs still work.
