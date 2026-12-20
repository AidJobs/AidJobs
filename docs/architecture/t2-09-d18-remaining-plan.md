# T2-09 remaining — labelled score, production fill, D-18 visible Remote / Hybrid

**Status:** Investigate + plan only. **STOP — no build, no merge of this plan PR, no export, no `--apply`, no D-18 UI until the owner approves the matching phrase.**

**Evidence date:** 20 December 2026, about 23:30–00:20 IST. Live frontend tip `f74130f56f158dba5c7157d5f3d45c449a6b8cb7` (PR #602). Healthz `git_sha` `cd540fef`. Handover docs still name `2424b7e7`; that lag is known and held until after the ISR measure.

**Owner decision already made:** finish the ISR / caching measure before T2-09 production work. Any merge to `main` publishes Vercel and cold-starts ISR.

**Prior slice:** T2-09 slice A, PR **#585** squash `0b5eba2c` — `work_modality` field + detection + score harness. **No** public Remote UX. Original plan: `docs/architecture/t2-09-work-modality-plan.md` (investigate tip `ce8f0019`; §1 is now historical).

**Debt / decision:** `technical-debt-plan.md` T2-09; **D-18** — Remote filter and badge show only fully remote jobs; hybrid is its own label. Visible change, only after a hand-labelled test of about 200 US jobs.

**Brand:** AidJobs is a hiring and talent **platform**. D-18 copy stays arrangement language (Remote, Hybrid, opportunities, careers). Do not introduce “job board”.

**This chat did not:** crawl, write the jobs database, reindex, run export, run backfill `--apply`, change public Remote UX, merge, or deploy.

---

## 0. What is already true

| Item | State at `f74130f5` / live 20 Dec |
| --- | --- |
| Slice A code | **Live.** Persist writes `jobs.work_modality` as `remote` \| `hybrid` \| `onsite` \| `unknown`. |
| Production fill | **Partial.** Recrawl has filled most active rows. Backfill `--apply` has **not** run. |
| ~200 US hand-label | **Not started.** No export CSV, no gold labels, no production score. |
| Public Remote UX | **Unchanged.** Filter / facet / composer / remote-nonprofit hub still use the one bucket `is_remote` \| `facts.remote`. Label `Remote / home-based / hybrid`. |
| Google markup | **Already strict (W-59).** TELECOMMUTE only for confirmed fully remote. Site filter and markup **still disagree**. |
| ISR hold | 12 h read due ~08:54 IST 21 Dec; leftover T6-05 48 h ~00:04 IST 22 Dec; T6-23 48 h ~20:54 IST 22 Dec. |

---

## 1. Investigate findings

### 1.1 Persist writes `work_modality`; production is no longer empty

`persist_candidate` calls `apply_remote_modality`. When title / place / description text is present, the payload gets `classify_work_modality(...)`. Admitted jobs always have a title, so crawl saves classify. `work_modality` is in `LOAD_COLUMNS` and `VALIDATED_FIELDS`. A stored `NULL` fills on the next successful persist. A recrawl **overwrites** when the new token differs. There is no CHECK constraint.

`observe_known` writes only `last_seen_at`, so listing-only observations do not fill the column. Package R `backfill_remote_modality.py` still writes `is_remote` only. `backfill_work_modality.py --apply` is the other writer and has not been approved.

**Production read-only counts** (20 Dec 2026; `aidjobs_readonly`; `transaction_read_only=on`; tunnel closed after):

| Set | Count |
| --- | --- |
| All jobs | 5,398 |
| All `work_modality` NULL / filled | 3,054 / 2,344 |
| Active, not deleted | 2,528 |
| Active NULL / filled | **272 / 2,256** |
| Active tokens | `unknown` 1,566 · NULL 272 · `hybrid` 246 · `remote` 234 · `onsite` 210 |
| US active (`country_iso='US'`) | 792 |
| US active NULL / filled | 136 / 656 |
| US active tokens | `unknown` 312 · `hybrid` 171 · `onsite` 138 · NULL 136 · `remote` **35** |
| Active `is_remote` true | **804** (matches live Work facet Remote **804**) |
| US active `is_remote` true | 335 |

Slice A **does** write on persist. Production is **not** empty. Fill is incomplete: 272 active rows still NULL. Among US active jobs, stored `remote` is 35 while the public Remote bucket is 335 — the old `is_remote` bucket is still much wider than fully remote.

Public job API already returns the column. Live example, 20 Dec: `GET /api/jobs/7386602a-dbf8-472c-904d-4e619b8a1812/public` → `work_modality: "hybrid"`, `facts.modality: "Hybrid"`, `is_remote: true`.

### 1.2 Public Remote filter, badge, facet, chips, composer, landings

Public discovery still keys off `isRemoteModality` / `is_remote_modality`: `is_remote === true` **or** `facts.remote === true`. Hybrid sets both.

| Surface | Live / code behaviour |
| --- | --- |
| Work facet | One value `Remote`. Live discovery 20 Dec: open **2,528**; facet Remote **804**; `__none` 1,724. Homepage Filters sheet after JS: `Remote / home-based / hybrid` (count **796** on that paint). |
| Filter key / composer | `work=Remote`; composer token key `Remote`, label `Remote / home-based / hybrid`. |
| First 100 Remote-filter cards | `Hybrid` 37 · `Remote / Hybrid` 5 · `Home-based` 5 · `Remote / Home-based` 1 · exact `Remote` 52. Hybrid jobs **are inside** the Remote result. |
| List / panel chips | Can already say `Hybrid` / `Home-based` / `Remote` **inside** the Remote bucket. |
| Job leaf | `/jobs/analyst-donor-finance-management-7386602a-dbf8-472c-904d-4e619b8a1812` shows **Hybrid**. |
| `/hubs/remote-nonprofit` | Membership is US-domestic nonprofit **and** `is_remote`. Hub HTML contains `Hybrid`. |
| `loadPublicJob` | Maps `work_modality` and does not use it for filter or badge. |
| Title facts | `facts.remote` / `facts.modality` from title+description kinds. Location is not an input. `facts.work_modality` was not added in slice A. Catalogue SELECT loads `is_remote`, not `work_modality`. |

`search.py` Meilisearch line `work_modality = 'remote' OR work_modality = 'hybrid'` is **not** the public Work facet. PublicSite uses the in-memory discovery path.

### 1.3 Google markup and the site filter still disagree

W-59 `isConfirmedFullyRemote` requires `facts.modality` exactly `remote`, plus title/place Remote or explicit fully/100% remote, and no hybrid / office / negation signs.

Live hybrid job above: page shows Hybrid; JobPosting JSON-LD has **no** `jobLocationType: TELECOMMUTE`. That markup result is correct. The site still lists the same job under Remote.

Home-based remains a second, smaller disagreement even after D-18 if chips stay `Home-based` while markup requires modality exactly `remote`. This plan keeps W-59 unloosened. Home-based stays inside the D-18 **Remote** filter (slice A maps home-based / WFH into `work_modality='remote'` when there is no hybrid conflict). Markup for home-based stays a later owner choice, not this remaining slice.

### 1.4 Labelled-score gate — what is still missing

Scripts exist. The gate has not been run.

| Piece | Current state | Gap |
| --- | --- | --- |
| Export | `export_work_modality_sample.py`; readonly; `--n 220`; `--seed 20261219`; strata include `or_remote` | CSV columns: `id,gold,org_name,title,location,description`. **No `places`.** Description capped at **4,000** chars. Seed not written into the file. US filter is `status=active` + `country_iso=US`, not the deadline open-job helper. |
| Labels | Owner is gold. Tokens `remote` \| `hybrid` \| `onsite` \| `unknown`. Blind (`gold` empty). | No CSV created or committed. Keep the labelled file **off git** unless the owner later consents. |
| Score | `score_work_modality.py`; `--strict` exits 1 on fail | Pass bar: precision(`remote`) ≥ **0.95**; recall(`remote`) ≥ **0.70**; **zero** predicted `remote` on gold `onsite`. |
| Synthetic fixture | 21 rows | Not the ~200 US gate. |

If the bar fails: tighten `classify_work_modality`, rescore, **do not** open D-18 UI, **do not** `--apply`.

**Recommend before labelling:** a small export follow-up so the score sees the same `places` and full description persist uses. Otherwise a pass/fail can disagree with production classification.

### 1.5 Safe order

1. Record ISR 12 h / 48 h measure. **No merge to `main`** until that measure is recorded, unless the control room later says a named merge is safe. Docs-only merges also publish Vercel.
2. After plan approve: export-script follow-up (places + full description + seed recorded). Merge of that follow-up still waits for the ISR hold.
3. Readonly US export → owner labels ~200 → `score_work_modality.py --strict`.
4. D-18 visible UI **only after** the score passes, and only after the ISR hold.
5. Backfill dry-run (readonly) after the score. `--apply` only with a verified jobs dump **and** a separate approve.

**D-18 must not key the live filter off stored `jobs.work_modality` while 272 active rows are NULL.** Recommend: after the score passes, derive public Remote / Hybrid from the scored classifier at title-facts / catalogue rebuild time, including location and places. Keep `is_remote` OR-true until that UI ships. Backfill is the stored-column consistency write for admin, SQL, and remaining NULLs; it is **not** a prerequisite for a facts-based D-18 UI.

Home-based stays inside Remote. Hybrid is its own Work value **and** its own badge.

---

## 2. Remaining PRs and ops (exact)

One merge at a time. This plan PR stays unmerged until the owner asks.

| Step | Kind | What | When |
| --- | --- | --- | --- |
| **P0** | Docs PR (this) | `docs/architecture/t2-09-d18-remaining-plan.md` only | Open now. **Do not merge** until the owner asks, and not before the ISR 12 h / 48 h measure unless the control room names an earlier docs merge. |
| **P1** | Code PR, backend | Export follow-up: add `places`, full description, record `seed` / `n` beside the CSV. Tests for the export shape. No persist / UI change. | After approve-plan **and** after the ISR hold. |
| **O1** | Ops, readonly | Production US sample export, `--n 220`, `--seed 20261219`. | After P1 is live, or after plan approve if the owner accepts the current export gaps in writing. Separate approve. |
| **O2** | Owner | Hand-label ~200 rows. Prefer `unknown` over guessing. File stays local. | After O1. |
| **O3** | Ops, offline | `score_work_modality.py --csv <labelled.csv> --strict`. Record precision / recall / false remotes. | After O2. |
| **P2** | Code PR, backend | **Only if O3 fails.** Tighten classifier + fixtures. Then repeat O1–O3 if the sample text changed; otherwise rescore the same gold file. | After a failed score. |
| **P3** | Code PR, public + discovery | **D-18 UI.** Remote filter/badge = fully remote only; Hybrid own facet + badge; composer; remote-nonprofit hub; facts/index. Platform copy. | Only after O3 **passes** and after the ISR hold. Separate approve. |
| **O4** | Ops, readonly | `backfill_work_modality.py` dry-run. | After O3 passes. Separate approve. |
| **O5** | Ops, write | Jobs dump, then `backfill_work_modality.py --apply` as `aidjobs_app`. | After O4, dump verified, **separate** approve. |
| **P4** | Docs catch-up | Ledger / current-state / debt-register / T2-09 row / AGENTS Now: drop “never written”; record score, D-18, backfill. | After the ISR measure window, with the later docs PR. **Not this plan PR.** |

P1 and P3 both deploy Vercel on merge. Do not stack them with the ISR measure.

---

## 3. File ownership

### P1 — export follow-up (backend)

- `apps/backend/scripts/export_work_modality_sample.py`
- `apps/backend/scripts/score_work_modality.py` only if CSV columns change
- tests for export columns / places

Do not edit `PublicSite.tsx`, `jobs.ts`, `jobPostingJsonLd.ts`.

### P3 — D-18 visible UI

**Public site**

- `apps/frontend/lib/site/jobs.ts` — Remote predicate = fully remote; Hybrid predicate; labels `Remote` and `Hybrid`
- `apps/frontend/components/site/PublicSite.tsx` — facet, pills, counts, chips, hint, country shortcut
- `apps/frontend/components/site/job/JobFactChips.tsx`
- `apps/frontend/components/site/JobPageView.tsx`
- `apps/frontend/lib/site/composerSuggest.ts`, `composerDraft.ts`
- `apps/frontend/lib/site/landings.ts`, `LandingPageView.tsx`
- `apps/frontend/lib/site/toRawJob.ts` if cards must carry the new facts
- Keep `apps/frontend/lib/site/jobPostingJsonLd.ts` W-59 logic; add agreement tests only

**Discovery / facts / landings (counts would be wrong if only the UI changed)**

- `apps/backend/app/title_facts.py` — public remote/hybrid from scored classifier, with location/places
- `apps/backend/app/title_facts_cache.py` — SELECT needs location / places / description already used
- `apps/backend/app/public_search_index.py` — facet `work` values `Remote` and `Hybrid`; mention match
- `apps/backend/app/landings.py` — `remote-nonprofit` membership = fully remote only
- `apps/backend/contracts/remote_modality.py` — chip helper only if chips must match the new filter

**Optional in P3, not required for the visible change**

- Legacy `search.py` / `rerank.py` OR-hybrid path
- Job HTML fallback description that still says Remote from `is_remote`

**Do not edit in P3 unless the owner expands scope:** admin `JobInspector.tsx`; W-59 markup rules; `is_remote` OR-true persist semantics.

### O1–O5

Scripts already on tip. No new writer except `--apply` under O5.

---

## 4. Tests

**P1:** export writes `places`; description is not silently truncated below persist; seed recorded; readonly role refused if not `aidjobs_readonly`. Fail-old on current export.

**P2 (if needed):** new fixtures for the failing gold cases; existing `test_remote_modality.py` stays green.

**P3:** fail-old tests that today lock the one bucket:

- hybrid job is **out** of Remote filter / facet / composer / remote-nonprofit hub
- hybrid job **in** Hybrid facet / badge
- fully remote and home-based stay in Remote
- `WORK_STYLE_REMOTE_LABEL` is no longer `Remote / home-based / hybrid`
- W-59 still refuses TELECOMMUTE for the live hybrid fixture
- discovery mention `work:Remote` and `work:Hybrid`

Frontend Jest + typecheck + lint ceiling. Backend `test_ux11_public_search.py`, `test_remote_modality.py`, `test_title_facts.py`, landings tests. Independent review: public surface.

**O3:** synthetic fixture is not a substitute for the ~200 US `--strict` run.

---

## 5. Live checks (after the matching merge or ops step)

Read-only. No crawl. No signed revalidate. No jobs write.

**After P1 merge:** healthz ok; dry export not required live. Confirm public Remote UX **unchanged**.

**After O1:** CSV row count ~220; `gold` empty; places present if P1 shipped. Do not commit the CSV.

**After O3:** record the four bar numbers. If fail, stop.

**After P3 merge:**

- Homepage Work style shows **Remote** and **Hybrid**, not `Remote / home-based / hybrid`
- Discovery `work=Remote` total is **below** today’s 804 and excludes a known hybrid id (`7386602a-…`)
- Discovery `work=Hybrid` includes that hybrid id
- Hybrid job leaf still has no TELECOMMUTE; Remote badge is absent; Hybrid badge present
- `/hubs/remote-nonprofit` no longer lists that hybrid job
- Composer can mention Hybrid
- `/`, one job leaf, `/country/us`, `/sitemap.xml`, `/robots.txt` still 200; robots unchanged
- healthz ok / search_index ready

**After O5:** readonly recount of active NULL `work_modality` near 0; dry-run would-update near 0; public UX unchanged if P3 already keyed off facts.

---

## 6. Approve phrases

**This plan (later):**

**Approve plan T2-09 remaining (export places, ~200 US hand-label score, D-18 Remote/Hybrid UI after the score, backfill only with dump; hold merges until after the ISR measure)**

Approving that phrase covers writing P1 after the ISR hold. It does **not** cover merging this plan PR, merging P1/P3, production export, owner labelling itself, backfill `--apply`, or D-18 UI.

**P1 merge (later, names the head SHA):**

**Merge P1 T2-09 export follow-up at approved head \<sha\>**

**O1 export:**

**Approve T2-09 readonly US work_modality sample export**

**O3 / P3 gate, after a recorded pass:**

**Approve build T2-09 D-18 (Remote filter and badge fully remote only; Hybrid its own label)**

**O5 apply:**

**Approve T2-09 work_modality backfill --apply (dump verified)**

Each merge still needs its own phrase naming the head commit.

---

## 7. Out of scope

- Merging this plan PR, #601, or any other open PR in this chat
- Starting the 12 h / 48 h ISR measure
- Production crawl, reindex, host deletes, throwaway Lightsail
- Backfill `--apply` without dump + named approve
- Changing Google markup / loosening W-59
- Raising ISR TTL; robots; Pro
- T2-08 PR2; T2-19 pay; T1-03; T1-01
- Ledger / current-state / debt-plan catch-up (later docs PR)
- Committing the ~200 US gold CSV unless the owner later consents
- Rewriting `is_remote` to fully-remote-only before D-18 UI
- Treating a synthetic 21-row score as the D-18 gate

---

## 8. Recommendation

Do not start D-18 UI on today’s one-bucket filter. Slice A already writes the field; production is partly filled; the public Remote facet still has **804** jobs, and the first Remote page is full of Hybrid chips. Score the classifier on ~200 owner-labelled US jobs first. Fix the export so that score sees `places`. Ship D-18 from scored facts, not from a half-empty column. Backfill the stored column only after a dump and a separate approve. Hold every `main` merge until the ISR measure is recorded.

**STOP.** Plan PR only. No build. No merge.
