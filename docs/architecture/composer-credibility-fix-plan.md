# Composer credibility fix plan

**Status:** **Done** 10 December 2026 — merged [PR #463](https://github.com/AidJobs/AidJobs/pull/463) as `233c3653` at approved head `34034875`. Preview live-check passed; Render Live on that tip still confirms production BE match.

**Evidence:** Full usage audit the same day — live API **270** cases across all composer usage classes + browser paths for draft/commit, `@` drill, Recent, Clear, and zero-match. Failures mapped to classes A1, A4, A7, B, B4/D2, C3 (and empty-list fidelity). Classes A2, A3, A5, C1, C2 passed clean on the API.

**Related (do not override):** `composer-cursor-model-plan.md` (compose → Enter model, locked), `public-discovery-direction.md` (UX-32), `public-filter-consistency-plan.md` (Remote / work), `brand-positioning.md`, growth plan §4 design rules. This plan **amends** match behaviour and a few coexistence edges; it does not reopen draft-vs-committed or landings-from-composer.

**Product goal:** A hiring user composing free text and `@` mentions must get a list that matches what they meant. Structured `@` already works; free text, leftovers, empty/Clear races, Recent restore, Closing counts, and `@Remote` do not.

---

## 1. What is wrong (locked from audit)

| Class | Failure | Root (code) |
| --- | --- | --- |
| **A1** | Free-text substring: `wash`→Washington; `UK`→Ukraine; `USA`→Jerusalem / Lusaka / “usage”; `Britain`→0 while `@GB`≈98 | Backend `matches_text` / frontend `matchesText`: `word in hay` with no boundaries; country `ALIASES` unused on commit |
| **A1** | Stop-ish tokens (`for`, …) and stem gaps (`program`/`programme`, `partnership`/`Partnerships`) | Same matcher; title stop list exists only for title facets, not for `q` |
| **A4** | `wash at @Country` keeps `q=wash at`; connectors can zero real hits; wash+`@US` still Washington | `insertMention` flushes `parseAtQuery().before` into text; no commit-time cleanup |
| **A7** | Ghost demos use `@Remote`; `@` drill has no Work | `AT_KINDS` omits `work` (token/`jobMatchesTokens` already support it) |
| **B** | Zero-match / Clear can show full catalogue + Closing again | Idle **soft** revalidate from first paint can finish after a later replace and overwrite `listJobs` (soft uses the same `setListJobs(result.items)` path); Closing meta/day fetches ignore composer filters |
| **B4 / D2** | Recent restore keeps prior org/country pills; Recent labels store leftover text | `onRecentSelect` sets draft+committed only; `recentFromCommit` stores raw `snap.text` |
| **C3** | “N close within 10 days” / Closing strip ignore committed search | `useDiscoveryList` closing meta + `fetchClosingDayJobs` omit `q` / `mention` / pills |

### `@` kinds this plan covers

| Kind | In `@` drill today | Audit | This plan |
| --- | --- | --- | --- |
| org, country, role, hub, sector, function, contract | Yes | A3/A5 **passed** (structured match) | **Regression** — keep AND/OR; free-text precision (P1) applies whenever `q` is combined with any of these; live check samples **each** kind × text (not only country/org) |
| work / Remote | **No** (demos only) | A7 **failed** | **P6** — add to `@` drill |
| Free-text → auto `@role` / `@function` / `@sector` | N/A | Not a failure | **Out of scope** — users pick those via `@` (or title-word text). Promotion (P2) is country aliases (+ optional exact org label) and connector strip only |

**Out of scope for this plan (do not expand):** LLM parse; shareable filter URLs; `@level` / `@language`; auto-promoting typed role/function/sector phrases into `@` mentions; landing redesign; crawler / reindex; changing AND/OR of mentions; pill↔mention soft-merge.

---

## 2. Decisions (recommended — locked when you approve)

### 2.1 Match precision (A1)

1. **Word-boundary match** for each free-text token on both backend `matches_text` and frontend `matchesText` (same rule). A token matches if it appears as a whole word in the haystack (Unicode-aware letter/digit boundaries), case-insensitive.
2. **Light token folding** (shared list, FE+BE): before matching, fold common nonprofit spelling pairs so boundary match still works: `programme`↔`program`, `organisation`↔`organization`, and strip a single trailing `s` when the stem length ≥ 4 (so `partnership`↔`Partnerships`, `monitor`↔`Monitoring` without matching `aid` inside random words).
3. **Do not** use unbounded substring; **do not** stem aggressively (no Porter); **do not** search description HTML beyond the existing haystack fields.

### 2.2 Commit-time promotion (A4 + A1 aliases)

On **Enter / Search / Recent rebuild of snapshot** (pure helper used by commit + tests), transform draft → snapshot:

1. **Strip connector / stop tokens** from free text when they are whole words: reuse and extend `TITLE_STOP` (`at`, `in`, `for`, `based`, `the`, `a`, `an`, `and`, `of`, `to`, `with`, `within`, `from`, `on`, `or`, `as`, plus `jobs`, `job`, `roles`, `role`, `work` when adjacent to a promoted place — see below). Remaining tokens stay as `q`.
2. **Promote country names and aliases** found as whole phrases in free text to `country` mentions (using `countries.ts` `ALIASES` + display names). Remove the phrase from `q`. Prefer existing mention of same kind+key (dedupe).
3. **Promote exact org catalogue labels** only when the free-text phrase equals a known org key/label from the current suggest catalogue (no fuzzy). Optional in PR 1 if catalogue is available at commit; otherwise PR 1 ships country+stop only and org phrase promotion is PR 1b same branch if cheap.
4. **Pattern trim:** phrases like `wash at`, `jobs in`, `based in`, `work in`, `roles at` → drop the connector word(s); keep meaningful tokens (`wash`, …) and promote the place/org if recognised.
5. Mentions already in the draft stay. Promotion never removes a user `@` atom.

Draft UI can still show what they typed until commit; after commit, **rewrite draft from the cleaned snapshot** (same as today’s `draftFromSnapshot`) so the field matches what is searched (no silent `wash at` left on screen). Dirty hint clears.

### 2.3 Empty / Clear / fetch races (B)

1. Every discovery fetch carries the **query key**; on response, apply only if `keyRef.current === key` used for that request (generation / stale-response guard). Soft and replace both.
2. Cancel scheduled idle soft-revalidate on query change / unmount.
3. Soft mode must **never** replace the list with a broader unfiltered result when a newer key is active (guard above is enough if soft also checks key).
4. When committed search or hard filters yield **total 0** and `load === 'ready'`: show only “No jobs match” — never seed jobs, never SEO island as the interactive list (already intended; guard makes it stick). Closing aside must also show empty / zero under the same filters (see 2.5).

### 2.4 Recent restore (B4 / D2)

1. Restoring a **search** Recent row sets composer draft+committed **and clears hard-filter pills and facet picks** (orgs, countries, sectors, deadlines, contract/level/openTo/work/language, day). Rationale: Recent means “that search”, not “that search AND whatever pills I left on”. Job and landing Recent rows unchanged.
2. After promotion (2.2), new commits store cleaned text — leftover labels like `United Kingdom · wash at` stop accumulating. Optional one-line migrate: when reading Recent, re-run promotion on stored snapshots so old bad rows clean up on display/restore.

### 2.5 Closing follows committed (C3)

Closing meta (day histogram + soon total) and Closing day job fetches **must** pass the same discovery filters as the main list: `q`, `mention`, org/country/sector/deadline pills, facets. Dependency array includes the query key. Pill “N close within 10 days” uses that filtered soon total (hide when 0, as today).

### 2.6 `@Remote` (A7)

1. Add `work` to the `@` drill kinds (label **Work style** / value **Remote** only — same as facet Package A).
2. Keep demos as they are; users can now pick `@Remote` for real.
3. Still **no** silent toggle of the Work-style facet from the mention (cursor-model §4.4).

### 2.7 Suggestion counts under committed (honesty)

When a committed search is active, `@` / typed suggestion **counts** = jobs matching that value **and** hard filters **and** committed snapshot (cursor-model §4.3). Catalogue membership (which orgs appear) may stay open-set; counts must not be vanity catalogue-wide. Facet rail counts already come from the filtered discovery response — ensure replace responses always refresh facets (including zero-match empty facets).

---

## 3. Build packages (one PR stream, ordered)

Ship as **one branch / one PR** unless review forces a split. Order inside the PR = dependency order; each package has its own tests so bisect stays possible.

| Package | Delivers | Depends on |
| --- | --- | --- |
| **P0** | Docs: this plan + short pointer in `public-discovery-direction.md` / ledger when Done | — |
| **P1** | Shared match helper (boundary + light fold) in FE; port same rules to BE `matches_text`; unit tests from audit cases (`wash`/`UK`/`USA`/`Britain`/`programme`) | — |
| **P2** | `promoteCommitSnapshot(draft, catalogue?)` pure module; wire Enter/Search; rewrite draft from cleaned snap; tests for leftovers + aliases | P1 (fold/stop shared) |
| **P3** | Fetch generation guard + cancel idle soft; empty list sticks | — (parallel with P1) |
| **P4** | Closing meta/day use full discovery query | P3 (same hook) |
| **P5** | Recent search restore clears hard filters; optional Recent re-promote on read | P2 |
| **P6** | `@` drill includes Work/Remote; committed-aware suggestion counts | P1 facets path |
| **P7** | Live check on www + records; ledger | All |

**Recommended merge shape:** single PR `fix/composer-credibility` from a clean worktree on `origin/main` (main folder may sit on DC maximize WIP — do not disturb it).

---

## 4. Implementation notes (files)

| Area | Likely touch |
| --- | --- |
| Match | `apps/backend/app/public_search_index.py` (`matches_text`, haystack unchanged); `apps/frontend/components/site/PublicSite.tsx` (`matchesText`); new `apps/frontend/lib/site/textMatch.ts` (+ BE mirror or shared test vectors JSON) |
| Promote | new `apps/frontend/lib/site/composerPromote.ts`; `composerDraft.commitSnapshot` callers; `Composer.tsx` / `PublicSite.onComposerCommit` |
| Fetch / Closing | `apps/frontend/lib/site/useDiscoveryList.ts` |
| Recent | `PublicSite.onRecentSelect`; maybe `recentHistory.ts` |
| `@` Work | `composerSuggest.ts` (`AT_KINDS`, kind list UI labels) |
| Tests | `composerDraft` / new promote tests; BE `test_ux11_public_search.py` / new match cases; FE suggest tests for `work` in `@` |
| Docs | this file; `public-discovery-direction.md` live-check bullets; ledger Done record |

**Safeguards:** no production crawl; no DB write; no `.env` prints; no staging of forbidden diagnose scripts; do not push `main`.

---

## 5. Acceptance (preview then www)

Every audit class that failed must pass; classes that passed must not regress.

### 5.1 Match (A1)

1. `q=wash` → WASH / water-sanitation style roles dominate; Washington-only location hits drop out.
2. `q=UK` → not Ukraine-only bleed; prefer promoting to `@GB` on commit (see 5.2) so free-text `UK` becomes country mention.
3. `q=USA` → not Jerusalem / Lusaka / “usage” hits.
4. `q=Britain` after promote → same idea as `@GB` (non-zero when GB jobs exist).
5. `q=programme` and `q=program` both hit programme titles.
6. Structured `@country:GB` / `@org:…` unchanged from audit pass.

### 5.2 Promote (A4)

1. Type `wash at` → `@United Kingdom` → Enter → snapshot text is `wash` (or empty if wash also promoted—**keep wash**), mention `country:GB`; field shows cleaned composition; list is UK ∧ wash-credible, not Washington junk.
2. `jobs in Kenya` → Enter → `@Kenya` (+ empty or residual text stripped); list = KE.
3. `work in` + `@KE` alone no longer zeros a real `work`+KE hit via connector poison.
4. Existing `@` atoms never dropped by promotion.

### 5.3 Empty / Clear (B)

1. Commit nonsense `q` → “No jobs match” only; no full JobRows; no SEO island as UI; Closing aside empty or 0 soon under that `q`.
2. Clear search → full open set returns once; no bounce back to a previous filtered list from a late soft response.
3. Rapid Clear ↔ commit ↔ `@` pick does not show the wrong generation’s rows.

### 5.4 Recent (B4)

1. Apply Organisation pill UNICEF → restore Recent `Kenya · wash` (country+text only) → **no** `org=UNICEF` in the discovery request; list is Kenya ∧ wash only.
2. New commits do not create Recent rows labelled `… · wash at`.

### 5.5 Closing (C3)

1. Commit `@Nature Conservancy` → “N close within 10 days” is the soon count **inside** that org (0 hides the control).
2. Closing day strip jobs are all Nature Conservancy (or empty).

### 5.6 `@Remote` (A7)

1. `@` → Work style → Remote inserts a work mention; Enter filters to remote modality; facet Work style not auto-toggled.
2. Ghost demos still non-interactive.

### 5.7 Counts

1. With a committed org mention, `@` country row counts are ≤ that org’s jobs in each country (not catalogue-wide).

### 5.8 Regression smoke (passed classes — every `@` kind)

1. Single `@` each: org, country, **role**, **function**, **sector**, hub, contract — list matches that dimension only.
2. Text + `@role`, text + `@function`, text + `@sector` (AND); two orgs → OR; org×country → AND; pill org ∩ mention country → AND; conflicting pill org ∩ mention org → empty with honest copy.
3. Draft `@` pick does not change the list until Enter/Search.
4. Saved ∩ committed still ANDs (spot-check one save).

---

## 6. Live check script (www, after merge)

Desktop 1366 expanded + phone 390:

1. A1 samples: wash, UK, USA, Britain, programme/program.
2. A4: `wash at @United Kingdom`; `jobs in` + `@Kenya`; interleaved text+`@org`+`@country` (not only Kenya).
3. `@` variations: one commit each for **role**, **function**, **sector**, hub, contract; plus `Officer`+`@role` (or live role label) and a function/sector × country pair.
4. Nonsense commit → empty only; Clear → full set stable.
5. Recent restore after setting an Organisation pill.
6. Closing count with `@` org committed.
7. `@` → Remote → Enter.
8. Suggest count spot-check under committed org.
9. Phone: Search button commit; no Recent in drawer (unchanged).

Record under ledger when Verified. No admin; no crawl.

---

## 7. Test vectors (minimum — put in unit tests)

| q / snapshot | Expect |
| --- | --- |
| `wash` | no match on hay containing only `washington` |
| `uk` | no match on hay containing only `ukraine` / `sukhumi` without `\buk\b` |
| `usa` | no match on `jerusalem`, `lusaka`, `usage` |
| `programme` / `program` | match either spelling in title |
| `partnership` | match `Partnerships` |
| promote `wash at` + mention GB | text `wash`, mention country GB |
| promote `uk` alone | mention country GB, text empty |
| promote `united kingdom` | mention GB |
| promote `britain` | mention GB |
| stale soft | response with old key discarded |

Mirror the same vectors in BE tests so FE/BE cannot drift.

---

## 8. Risks

| Risk | Mitigation |
| --- | --- |
| Boundary match too strict for hyphenated titles | Treat hyphens as boundaries both sides; keep light fold |
| Promotion surprises users | Rewrite field from cleaned snapshot so UI matches search; dirty hint if they edit again |
| Soft-guard misses an edge | Key check on every response path; cancel idle |
| Closing perf | Still size=1 meta; same filters; no extra full scans |
| Count queries heavy | Reuse filtered facet payload from main replace; no extra round-trip if facets already returned |

---

## 9. Rejected alternatives

| Idea | Why not |
| --- | --- |
| Fix only Kenya/wash examples | Audit showed class-wide failures (UK/USA/Britain/connectors/races) |
| LLM query parse | Out of stream; slow; nondeterministic |
| Substring kept + denylist of places | Whack-a-mole; Jerusalem/Lusaka prove it |
| Recent restore keeps pills | Confirmed sticky org poison |
| Separate PR per package before live check | More merge churn; races need match+promote+guard together for credibility |

---

## 10. Ask of the user

**Approve this plan** to build Packages P0–P7 from a new worktree on `origin/main` (leave any DC maximize WIP in the main folder untouched), through review and fixes. Merge still needs a named head commit after live check §6.

No implementation until you approve.
