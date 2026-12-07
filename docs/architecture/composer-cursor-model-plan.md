# Public composer — Cursor-style compose → Enter (holistic plan)

**Status:** **Approved by the user, 7 December 2026.** Approving the plan covers building Phases A–C, review, and fixes; merge still needs a named head commit. Recent (Phase E) stays a separate approval after live check. **Building** on branch `ux/composer-cursor-model`.

**Product reason (contract rule 15):** UX-32 aimed at Perplexity/Cursor-style discovery. Shipped multi-chip (PR #387) applied each `@` pick immediately and showed constraints as chips *above* the field. That is the wrong interaction model. Users must compose free text and multiple `@` mentions *inside* the field, then **Enter** (or Search) to apply.

**This is not a hotfix.** It replaces apply-on-pick + external chips with a compose/commit model and defines coexistence with the rest of the public site.

**Related:** amends `public-discovery-direction.md` (§1.3–§1.5, PR 2 wording, live check) in the same approval; `public-ux-direction.md`; `public-filter-consistency-plan.md`; `growth-and-seo-plan.md`; UX-25 landings; Recent depends on commit.

**Independent reviews:** Grok ([review](4332d236-c0a4-4dbd-9eba-3c2b926f4377)) and Composer ([review](f3019cff-9394-40f3-953b-6822a7c758f2)) both **Approve with changes**. §9 records reconciliation; body below is the amended plan.

---

## 1. User requirement (locked)

| Must | Must not |
| --- | --- |
| Type freehand in the composer | Jump to landing pages from `@` / typed picks |
| Use `@` for multiple structured picks in one composition | Apply the job list on each pick before Enter/Search |
| Mentions + free text stay **inside** the composer as editable content | Show a chip row *above* the field as the primary representation |
| Highlight `@` mentions in-field | Empty the field after a pick |
| Enter / Search applies the composed query | Steal Enter for free-text typeahead rows |
| Backspace (and × on a mention) removes a mention atom | Dual-mirror the same constraint into pills and mentions |
| Smooth phone + desktop; stay on `/` | Hand-rolled freeform contentEditable without a pure draft module |
| Visible Search control (desktop + phone) that commits | Remount the unfiltered SEO job list when a filter yields zero matches |

**Reference flow**

1. Empty/focused composer shows a **ghost typing demo** (examples only — not clickable, not applied). See §3.2.
2. User types free text and/or `@` picks into the field as **draft**. List still shows the **previous committed** search (or all open jobs).
3. **Enter** or **Search** → list = AND of free-text words + mentions; field keeps the composition with highlights. Dirty hint clears.
4. Edit draft (Backspace atom / × / type) → dirty hint returns → Enter/Search reapplies.
5. Composer Clear empties draft **and** committed search. Clear all / All open jobs clears hard filters too.

---

## 2. Holistic product model

### 2.1 Draft vs committed

| Layer | Lives in | Affects job list? |
| --- | --- | --- |
| **Draft** | Segment document in the composer | **No** |
| **Committed** | Snapshot in `PublicSite` after Enter/Search/Clear/starter-commit | **Yes** — only this feeds `matches()` for composer |

Hard filters (pills, facets, day strip) stay **immediate**. Composer replaces catalogue browse, not hard-filter chrome.

```mermaid
flowchart TB
  subgraph draft [Composer draft]
    FreeText[Free text segments]
    Mentions[Inline mention atoms]
    AtPanel["@ drill only"]
  end
  Commit["Enter / Search / starter"]
  subgraph committed [Committed search]
    CQ[Free-text words]
    CM[Mentions]
  end
  subgraph hard [Hard filters - live]
    Pills[Org Country Sector Deadline]
    Facets[Contract Level OpenTo Work Language]
    Day[Day / Closing soon]
    Saved[Saved view]
  end
  List[Job list on /]
  draft --> Commit --> committed
  committed --> List
  hard --> List
```

### 2.2 Interaction matrix

| Surface | Role | Interaction |
| --- | --- | --- |
| Composer draft | Compose | Inline text + mentions; `@` drill |
| Composer committed | Active search | AND with hard filters in `matches()` |
| Pills | Hard filters | Independent — **no** mirror from mentions. Labels stay honest; empty copy names both layers when zero |
| Facet rail / Filters sheet | Hard filters | Independent. Committed `@contract` does **not** toggle the rail; if a facet “all/clear” row looks idle while a mention of that kind is committed, show a short line that the composer search still applies |
| All open jobs | `clearAll` | Hard filters + draft + committed |
| Saved | View | **Keep current view** on commit; committed search **ANDs** with Saved (Saved ∩ search). Acceptance must cover this |
| Closing soon / day | Time filters | Live; AND with committed. Counts follow committed, not draft |
| Job detail More from org/country | Sets pill | Can AND against a committed org mention → empty; acceptance + empty copy |
| SEO landings | Separate SSR | Composer picks are **buttons with no rendered `href`**. Docs §1.5 stop calling composer a landing destination. Sitemap/shares unchanged |
| `?job=` / `/jobs/…` | Panel / leaf | Unchanged |
| Recent (Phase E) | Device history | On commit: store snapshot; **dedupe identical** snapshots (move to top); shared cap 10 with job/landing opens; **no** stale result count stored |
| UX-11 later | Server search | Same serialisable snapshot `{ text, mentions[] }` |

### 2.3 AND / OR

- Free-text words: AND (`matchesText` on **text segments only** — mention labels never enter the text matcher).
- Mentions: AND across kinds, OR within kind (`jobMatchesTokens`); **dedupe by kind+key** on insert.
- Committed × hard filters: AND.
- Pill ∩ mention conflict: v1 keeps AND; empty state copy must name both (not silent zero). Soft-merge later if needed.

### 2.4 Remove failed representation

| Stop | Replace |
| --- | --- |
| Chips above field | Inline mention atoms |
| Apply-on-pick + pill mirror | Draft insert; commit applies |
| Live `query` in `matches()` | Committed snapshot only |
| `composerOnlyTokens` split | All mention kinds via `jobMatchesTokens` on committed |
| Debounced live preview of draft | **Deleted** — list changes from composer only on commit/Clear/All open jobs/starter |

---

## 3. Composer specification

### 3.1 Draft engine (pure module first)

`lib/site/composerDraft.ts` (name flexible) is the source of truth — **unit-tested without the DOM**:

```ts
type DraftMention = { id: string; kind: ComposerTokenKind; key: string; label: string };
type DraftSegment = { type: 'text'; text: string } | { type: 'mention'; mention: DraftMention };
type ComposerDraft = { segments: DraftSegment[]; caret: CaretPos };

// Required ops: insertText, insertMention (dedupe kind+key), deleteMentionAtCaret,
// backspaceAtom, activeAtQuery(caret), commitSnapshot(), plainText(),
// textForMatches() /* text segments only */, isDirty(draft, committed)
```

**Active `@` range = f(caret, segments)** — not trailing-regex on a full serialised string. `parseAtQuery` may remain as a helper for the active text run only.

**UI adapter:** render segments inside the composer shell as text runs + **atomic** mention marks (inline chip look). Prefer a **segment-driven field** (custom composer input), not a from-scratch freeform `contentEditable` that mutates `innerHTML`. A maintained editor dependency is allowed only with explicit IME/paste/undo policy; default is the pure segment module + thin React adapter.

Paste: plain text only; strip unknown nodes. IME: do not treat Enter as commit while `isComposing`.

### 3.2 Empty-state demos (replace starter shortcuts)

**Not** tappable “Try …” chips that run a search. When the composer is empty (and focused or idle on home), play **five rotating ghost examples** inside the field — animated as if a user is typing, one word/mention after another. **Examples only:** not buttons, not inserted into a real draft on tap, not applied to the job list. Typing, focusing to edit, or opening `@` cancels the demo.

**Locked scripts (7 December 2026, user):** varied order, SDG-relevant themes, full job-style free text, no Oxfam, no Palestine, no Kenya/UNICEF monoculture. Soft-swap a label only if that org/place has zero open jobs on ship day.

1. `MEAL Officer` → **@United States** → **@Church World Service** *(text → location → org)*
2. **@Plan International** → `Programme Manager` → **@Nigeria** *(org → text → location)*
3. **@Ethiopia** → **@Remote** → `Education in Emergencies Officer` → **@SOS Children's Villages** *(location → remote → text → org)*
4. **@Remote** → `WASH Coordinator` → **@WaterAid** → **@United Kingdom** *(remote → text → org → location)*
5. `Climate & Resilience Specialist` → **@Nature Conservancy** → **@Brazil** *(text → org → location)*

### 3.3 Insert vs commit

| Action | Effect |
| --- | --- |
| Empty-state demo | Ghost only — never commits, never becomes draft on tap |
| `@` pick / typed catalogue row | Insert mention (or title-word text) into **draft**; close `@` panel; caret after atom; **list unchanged** |
| Enter while `@` drill open | Insert highlighted `@` row into draft (same as click) — **does not commit** |
| Enter while free-text suggestion panel open | **Commit** (free-text rows are **click/tap only** — they must not steal Enter) |
| Enter with panels closed | Commit if dirty; no-op if clean |
| Search button | Always commit current draft (even if clean → refresh snapshot) |
| Shift+Enter | Newline |
| Escape | Back/`@` close (existing drill) |

### 3.4 Visual / layout

- Inline mention marks (sage fill, hairline, label, × ≥ 24px hit on phone).
- No chip strip above the shell.
- Dirty hint when draft ≠ committed: `Enter to search` (or Search), placed so it remains visible with the phone keyboard open (above the bottom bar panel, not under the keyboard).
- Visible **Search** control next to Clear on both widths.
- Grow-while-typing unchanged; **max height** caps on phone so draft + panel cannot cover the whole list; panel scrolls.
- Suggest rows: buttons only; **no `href`**.

### 3.5 Clear

| Control | Clears |
| --- | --- |
| Composer Clear | Draft + committed |
| Pill / facet clear | That hard filter only |
| Clear all / All open jobs | Everything |

`anyFilter` and result count use hard filters + **committed**, never draft.

### 3.6 Accessibility

- In-field mentions: labelled inline (e.g. `Organisation: UNICEF`) — **not** `role="option"`.
- Listbox roles only on the suggestion panel.
- Phone: `enterKeyHint="search"`.

---

## 4. Site-wide effects

### 4.1 `matches()` pipeline

```
saved/view ∧ pills ∧ facets ∧ day
∧ matchesText(j, committed.textForMatches)
∧ jobMatchesTokens(j, committed.mentions)
```

### 4.2 Empty results (critical)

Once open jobs have loaded, a zero-match filter must **never** remount the unfiltered SEO/`InitialJobsSeoList` catalogue as the user-visible list. Show only the empty state; copy names committed search and active hard filters (including pill ∩ mention).

### 4.3 Suggestion counts

Every count in starters / `@` / typed groups = open jobs matching that value **and** current hard filters **and** current committed search. Catalogue-wide vanity counts are forbidden.

### 4.4 Country / work special cases

- `@country` = ISO countries from the catalogue (as today). Global/Roster, Other places, Country not listed stay **Country pill only**.
- Remote: starter (and optional `work` mention) via `jobMatchesTokens` / modality — not `@work` in v1; not a silent Work-style facet toggle unless the user also uses the facet.

### 4.5 Session / refresh

Committed search is session UI state (not URL). Refresh clears it until Recent exists — state that in UX copy if needed. No shareable filter URLs in this step (growth plan).

### 4.6 Governance (same approval)

Amending this plan **also** amends in the same commit stream (docs can land with Phase A or a docs-first commit):

- `public-discovery-direction.md` §1.3 (inline mentions, commit on Enter/Search, no external chips, no apply-on-pick).
- §1.4 Recent: dedupe identical commit snapshots.
- §1.5: composer is **not** a landing destination; landings remain for sitemap/shares/direct URL.
- PR 2 / live-check wording updated; supersede 7 Dec external-chip amendment.
- UX-32 / ledger status after live check (Phase D).

---

## 5. Migration from PR #387

1. Remove `aj-composer-chips` UI, `mirrorTokenOn` / `Off`, live query matching.
2. Add `composerDraft` pure module + adapter; commit snapshot in `PublicSite`.
3. Rewrite `discoveryComposer` / suggest tests; add ≥15 pure draft reducer cases.
4. Fix empty-list path so filtered-empty never shows full SEO list.
5. Live check §7.

---

## 6. Build order

| Phase | Deliverable | Gate |
| --- | --- | --- |
| **0** | User approval of this document + discovery §1.3–1.5 supersession | User |
| **A** | Pure draft module + in-field mentions + `@` insert; picks do not commit; Search/Enter wiring stubbed or commit no-ops until B | Unit tests green |
| **B** | Commit wiring; `matches()` on committed; remove chips/mirror; dirty hint; Search; Clear/Clear all; empty-state fix; Saved ∩ search | Integration tests |
| **C** | Phone/desktop polish, IME-safe Enter, × hit targets, a11y, preview 390/1366 | Preview check |
| **D** | Live check on www; records | User verify |
| **E** | Recent (separate PR) | After D |

**Recommendation:** A+B+C as one PR if reviewable; else A then B+C. No long-lived production feature flag. No Recent until D.

**Out of stream:** landing = home UI; LLM parse; `@level` / `@language`; shareable filter URLs; UX-11.

---

## 7. Acceptance (preview then www; 390px keyboard open + 1366px)

1. Free text → Enter/Search commits; field keeps text; list filters.
2. Two `@` picks without Enter → two inline marks; list unchanged.
3. Enter → AND applies; URL stays `/` (or `/?job=`).
4. Free-text suggestion panel open → Enter commits (does not insert a typeahead row); typeahead rows need click/tap.
5. `@` panel open → Enter inserts highlighted kind/value.
6. Backspace removes one mention atom; dirty; re-Enter applies.
7. Composer Clear clears search; pills intact. All open jobs clears everything.
8. Pill AND committed mention; empty copy when conflict; **no** full-catalogue remount.
9. Commit while Saved → stays on Saved ∩ search.
10. Closing-soon count follows committed.
11. No landing navigation from composer.
12. Empty composer plays ghost demos (not clickable); real typing/`@` cancels them.

---

## 8. Risks

| Risk | Mitigation |
| --- | --- |
| Editor complexity | Pure segment module + thin adapter; ban freeform CE |
| Enter stolen by typeahead | Free-text suggestions click-only; `@` owns Enter only while drill open |
| Empty → SEO list | Explicit empty-only render path |
| Pill vs mention confusion | Empty copy; facet/composer still-applies line |
| Phone coverage | Max heights; dirty hint above keyboard; Search button |
| Doc drift | Phase 0 governance block |

---

## 9. Independent reviews and reconciliation

### 9.1 Grok — Approve with changes

([full review](4332d236-c0a4-4dbd-9eba-3c2b926f4377)) Critical: Enter vs free-text suggestions; unfinished editor; Saved contradiction; discovery docs not fully amended; false suggestion counts; empty search remounting SEO list; Recent dedupe; Search button; starters should commit.

### 9.2 Composer — Approve with changes

([full review](f3019cff-9394-40f3-953b-6822a7c758f2)) Critical: governance vs discovery §1.3; caret-based `@` not trailing `parseAtQuery`; dual latency must be intentional; empty pill∩mention copy; pure draft module; phone max height / IME; a11y role mistake on marks.

### 9.3 Reconciliation (locked into this document)

| Topic | Decision |
| --- | --- |
| Enter | `@` drill open → insert; free-text typeahead → click only; else → commit if dirty |
| Search button | Required both widths |
| Editor | Pure `composerDraft` + segment field; no freeform CE |
| Empty state | Ghost typing demos (§3.2) — not starter commits |
| `@` / typed rows | Draft insert only |
| Starter chips (PR #387 era) | **Removed** |
| Saved | Keep view; AND with committed |
| Live draft preview | Removed |
| Empty zero-match | Empty state only — never SEO full list |
| Docs | Amend §1.3–1.5 + live check in same approval |
| Recent | After live check; dedupe snapshots; no stored count |
| Open decisions from earlier draft | **Closed** by reconciliation (no further user choices required for v1) |

---

## 10. Ask of the user

**Approve this plan** to proceed with Phase A→C from a new worktree on `origin/main`. That approval also supersedes the 7 December external-chip amendment in `public-discovery-direction.md` as specified in §4.6.

No implementation until you approve.
