# Public discovery — composer, slim menu, Recent

**Status:** **Plan approved by the user, 5 December 2026.** Approving the plan covers building it, review, and fixes; merge still needs a named head commit. **PR 1 Done** (PR #366 + desktop facets restore PR #367). **PR 2 Done** (PR #369 + nested-picker polish PR #384 + multi-chip PR #387). **Composer Cursor-model Done** (PR #397 + mention-text PR #400). **PR 3 Recent Done** (PR #404 `4c8ea43d`; live-checked 8 December 2026). **Recent polish Done** (PR #406 `3259a883`; live-checked 8 December 2026). **Recent menu affordance Done** (PR #412 `d8eb26a9`; live-checked 8 December 2026: ⋯ More, branded Save/Remove, History icon on www). **Composer credibility Done** (PR #463 `233c3653` at approved head `34034875`; preview live-checked 10 December 2026; Render Live confirms BE match).

**Product reason (contract rule 15):** the side menu became a crowded catalogue (org / country / hub / sector / function / role) plus duplicate title-fact filters. Humans need search-first discovery (Perplexity / Cursor-style); SEO landings stay as URLs. This amends `public-ux-direction.md` where it disagrees.

**Related:** UX-25 landings already exist as separate pages; **landing page redesign is later**. UX-11 (server search) stays a separate step. Package E / crawler work stay out of this step. Holistic compose→Enter spec: `composer-cursor-model-plan.md`.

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

Desktop expanded menu also shows **Recent** below the facet sections (hairline separator). Collapsed icon rail: Brand · All jobs · Saved · settings · facet section icons — **no** Recent. Facet sections stay closed until the user opens them (remembered on this device).

**Amended 5 December 2026 (evening):** user restored desktop title-fact sections in the rail; they do **not** stay Filters-sheet-only on desktop. Phone still uses the Filters sheet (no title-fact lists in the drawer).

### 1.2 Filters — pills + phone sheet

- **Pills** stay with the composer on the main panel: Organisation · Country · Deadline · Sector; **Filters** pill is **phone-only** (`lg:hidden`) and opens Contract / Level / Open to / Work style / Advert language.
- **Desktop:** those five facets live in the **side menu** (individual sections), not duplicated as a Filters pill.
- Composer does **not** replace hard filters; it replaces **menu catalogues**.

### 1.3 Composer (centre of discovery)

- **Location:** today’s search slot — phone **bottom bar**; desktop **top of the job-list column**.
- **Grows in height while typing** so the full query stays visible (multi-line expand). Phone grows upward; desktop grows downward. Suggestions / `@` panels sit with the expanded composer, not clipped inside a one-line field.
- **Empty state (amended 7 December 2026):** five rotating **ghost typing demos** inside the field (examples only — not clickable, not applied). Scripts locked in `composer-cursor-model-plan.md` §3.2. Real typing / `@` / focus cancels the demo.
- While typing: **grouped suggestions** with counts — Countries · Organisations · Roles · Functions · Sectors · Hubs · Contract · title words. **`@` picks and typed catalogue rows insert into the draft** as inline highlighted mentions (or free text for title words). They do **not** change the job list until **Enter** or **Search**.
- **Compose → Enter (amended 7 December 2026):** draft vs committed. Mentions stay **inside** the field (no chip row above). Free-text typeahead rows are click/tap only (Enter commits). `@` drill Enter inserts the highlighted row. Search button commits. Clear empties draft + committed. Hard filters stay live and AND with the committed search. Stay on `/`; composer picks are buttons with **no** navigation to landings.
- **Credibility (amended 10 December 2026):** free-text match is word-boundary + light spelling fold (FE/BE); commit promotes country aliases and strips connectors; `@` drill includes Work style (Remote); Recent search restore clears hard-filter pills; Closing soon follows the committed search. Details: `composer-credibility-fix-plan.md`.
- **`@` pickers:** `@org`, `@country`, `@role`, `@hub`, `@sector`, `@function`, and **`@contract`** — searchable short picker with counts.
- Honesty: suggestions only from real open jobs / title facts. **No** Trinity-style invented categories. **No** LLM required for this step (optional “describe a search → plan” is later).

### 1.4 Recent (required)

- Expanded side menu: **Recent** — last **10** activities on **this device** (same storage idea as Saved; no account).
- Counts as activity: (1) opened a landing, (2) opened a job (panel or leaf), (3) **committed** a composer search (Enter/Search — one row per distinct snapshot; identical commits move to top; no stale result count stored).
- Skip: raw reloads, theme toggles, opening Filters without a choice.
- Newest first; max 10; duplicate of the same destination moves to the top. Empty copy: short line that places and searches will appear here.
- Each row one-tap jumps back (jobs → home detail panel; searches → restore composer; landings → landing URL).
- Per-row **⋯** (tooltip **More**) opens **Save** / **Remove from Saved** (jobs) and **Remove**; right-click opens the same menu. Job rows use a History icon (not the All-jobs briefcase).
- **Ship after** compose→Enter live check (`composer-cursor-model-plan.md` Phase E).

### 1.5 Landings (UX-25)

- Keep current separate pages (`/org/…`, `/country/…`, etc.) for **sitemap, shares, and direct URLs**.
- The composer is **not** a landing destination (amended 7 December 2026). Picks stay on `/`.
- **Branded shareable chrome Done** 8 December 2026 (PR #407): AidJobs header, sage atmosphere, familiar job rows, Share/copy/WhatsApp/LinkedIn/email, OG preview — still **not** a clone of the home search UI; **no page-specific filters** (user). Deferred: open main UI with that filter already applied.
- **Payload harden Done** 8 December 2026 (PR #415, `fb24b8b3`; live-checked): detail responses keep the true open-job count but list at most 100 newest cards; backend catalog cached in memory (startup + after crawl).

### 1.6 What this is not

- Not a chat-only product. Not removing landings. Not Cmd+K-only (phones need the visible field). Not UX-18. Not UX-11. Not Package E / crawler.

---

## 2. Build plan (approved)

**Working method:** new worktree from current `origin/main`; one PR stream below; self-review + CI + tests; preview at 390px and 1366px; live check after merge; update this file’s §3, `ux-build-plan.md` (UX-32), and the ledger.

### PR 1 — Slim menu (catalogues out; desktop facets stay) — **Done** (PR #366); **follow-on** restores desktop facets

### PR 2 — Composer + `@` pickers — **Done** (PR #369 + #384 + #387); Cursor-model **Done** (PR #397 + #400)

### PR 3 — Recent (last 10) — **Done** (PR #404 `4c8ea43d`)

Expanded desktop side menu only (not collapsed rail, not phone drawer). Device-local `aidjobs.recent`, max 10, newest first. Records: landing open, job open (panel or leaf), committed composer search (distinct snapshot; identical bumps to top; no result count). Skips raw reloads, theme, Filters-without-choice. Empty copy + one-tap restore.

**Live check item 7, 8 December 2026 (Verified):** on `www.aidjobs.co` after merge `4c8ea43d` — 1366px expanded showed Recent (empty copy, then committed `climate`); collapsed rail and ~390px phone drawer had no Recent.

### Recent polish — **Done** (PR #406 `3259a883`)

Primary + facet sections above Recent (hairline); facet sections default closed and remember open/closed; job left-click → detail panel; per-row Save / Remove.

**Live check, 8 December 2026 (Verified):** facets closed by default; Contract stay-open remembered; Recent under facets; left-click Recent job → `/?job=…` panel; right-click showed Save / Remove (unstyled until menu-affordance PR).

### Recent menu affordance — **Done** (PR #412 `d8eb26a9`)

Trailing ⋯ with Tip **More**; click opens branded popover (portal into `.aj-root`); labels **Save** / **Remove from Saved** / **Remove**; job row **History** icon; right-click keeps the same menu.

**Live check, 8 December 2026 (Verified):** ⋯ More + Tip; branded menu on www; Save / Remove labels; History icon on job rows.

**Out of scope for these PRs**

- Landing page visual redesign.
- LLM interpret-search.
- Server-side search / UX-11.
- Closing-soon duplication in the menu.
- Admin menu changes.

---

## 3. Live check (after merge)

On `www.aidjobs.co` at 390px (keyboard open) and 1366px:

1. Side menu slim as §1.1; phone Filters pill; desktop facets in rail.
2. Empty composer plays ghost demos (not clickable); typing cancels them.
3. Two `@` picks without Enter → inline marks; list unchanged; Enter/Search applies AND; field keeps content.
4. Free-text suggestion panel: Enter commits (does not insert a row); `@` panel Enter inserts.
5. Hard filter AND committed search; empty state never remounts the full SEO catalogue.
6. No landing navigation from composer; Closing soon / Saved still work.
7. Recent: committed searches appear when menu expanded — **Verified** 8 December 2026 (PR #404).

---

## 4. Success

Menu no longer scrolls through countries/roles or duplicate filters; first useful discovery is compose → Enter in the composer; Recent helps return visits; SEO landing URLs still work.
