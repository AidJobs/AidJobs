# J2 — Mid-tail landings plan

**Status:** Steps A+B Done 9 December 2026 ([PR #448](https://github.com/AidJobs/AidJobs/pull/448) `962f4921` at approved head `762f63b8`; contract `landing-page-contract.md`). Investigate Done same day. Step C (charity) still open.  
**Depends on:** J5 measure Done; J1 Step B org_type hygiene Done (cohort ~544 on live landings / **459+** at apply-day SQL).  
**Out of scope until separately asked:** production crawl, jobs-table rewrites, search reindex, renaming AidJobs.

## Goal

Ship **indexable mid-tail landing URLs** that match USA Keyword Planner demand (1K–10K band and strong near-tails), with **membership truth** (same rule as the independent-review lesson on `/hubs/nonprofit`: do not title a page for a keyword whose jobs are not really in that set).

## What already exists (live catalog, 9 December 2026)

| Surface | Path | Open jobs (catalog) | Mid-tail fit |
|---------|------|--------------------:|--------------|
| Nonprofit hub | `/hubs/nonprofit` | **544** | Head/primary: `nonprofit jobs` (title already `Nonprofit jobs \| AidJobs`) |
| NGO hub | `/hubs/ngo` | 1,153 | `ngo jobs` |
| Humanitarian | `/hubs/humanitarian` | 842 | `humanitarian jobs` |
| UN | `/hubs/un` | 646 | `un jobs` (secondary track; not in side menu) |
| International development | `/hubs/international-development` | 2,003 | `international development jobs` |
| US country | `/country/us` | (US-located; not nonprofit-only) | Weak for `nonprofit jobs usa` |
| State e.g. NY/DC | `/state/ny`, `/state/dc` | thin but present | Partial for city mid-tails |
| **Charity hub** | `/hubs/charity` | **404 / 0 jobs** | Listed in `HUBS` + `hub_membership`, but **no open job** matches `org_type=charity` or name `\bcharit(y\|ies)\b` |
| **Foundation hub** | `/hubs/foundation` | **this PR** | `org_type=foundation` inventory (**222** open / **12** orgs; **48** US) |
| Remote × nonprofit | `/hubs/remote-nonprofit` | **this PR** | **269** US-domestic nonprofit jobs with `is_remote` |

Frontend titles already map hub label → `{Label} jobs | AidJobs` (nonprofit/UN/foundation/remote-nonprofit special-cased). Charity would title correctly **if** the hub had members.

## Keyword → page map (from 8 Dec 2026 USA Keyword Planner)

| Keyword (USA vol) | Honest page | J2 action |
|-------------------|-------------|-----------|
| `foundation jobs` (1K–10K) | `/hubs/foundation` | **Build** — new hub; membership `org_type == foundation` |
| `philanthropy jobs` (1K–10K) | same foundation hub (intro + meta mention philanthropy) | **Copy** on foundation hub — no separate thin hub |
| `charity jobs` (1K–10K) | `/hubs/charity` | **Blocked on inventory** until membership or `org_type` data creates ≥3 open roles |
| `remote nonprofit jobs` (1K–10K) | `/hubs/remote-nonprofit` (recommended) | **Build** — hub membership: `is_us_domestic_nonprofit` ∧ `is_remote` |
| `social impact jobs` (1K–10K) | none honest today | **Defer** — no taxonomy |
| `new york nonprofit jobs` / DC | `/state/ny`, `/state/dc` | **Copy polish** only in J2 (already nonprofit-titled state pages) |
| `nonprofit jobs` / `ngo jobs` / `humanitarian…` | existing hubs | **No new hub** — optional intro/internal-link polish only |

## Recommendation (locked for this plan)

1. **Do not** invent a charity page by dumping the whole nonprofit cohort into `/hubs/charity` (membership lie).  
2. **Do** add a **foundation** hub (clear `org_type`, 222 jobs).  
3. **Do** add a **remote-nonprofit** hub (clear predicate, 269 jobs) aimed at `remote nonprofit jobs`.  
4. **Charity:** separate small follow-on — either typed `org_type=charity` sources where accurate, or a **narrow** name/type rule that yields real charity employers; ship the hub page only when count ≥ `INDEX_ON` (**3**, landing-page contract 9 Dec 2026).  
5. Keep UN/international hubs **out of** side-menu chrome (brand rule 9 Dec 2026); new mid-tail hubs discoverable via composer/search/sitemap, not a crowded nav.

## Ordered steps

### Step A+B — Foundation + remote-nonprofit + automatic landing shell (this PR)

1. Docs: `landing-page-contract.md` (INDEX appear≥1 / index≥3; brand line; sidemenu; no “from employers’ own sites”).  
2. Backend: `INDEX_ON = 3`; `org_count`; `foundation` + `remote-nonprofit` in `HUBS` / `hub_membership` (`is_remote`); tests.  
3. Frontend: HUBS + titles/intros; LandingShell (existing SideMenu); LandingPageView brand/discover/stats/CTA; `/?saved=1`; composer parity; tests.  
4. Ledger + this plan status; PR.

**Expected after landings rebuild:** `/hubs/foundation` ~222 jobs; `/hubs/remote-nonprofit` ~269 jobs.

**Gates:** plan approve → build → review → merge.

### Step C — Charity hub (inventory first; code only if rule changes)

1. Read-only list: which Live US sources could honestly be `org_type=charity` (not foundation, not UN).  
2. If ≥3 open US/global jobs after typing or a **documented** narrow rule, apply `org_type` via admin (J1B pattern) **or** ship a tiny membership tweak with tests.  
3. Until then: leave `/hubs/charity` absent from catalog (404); do not force-index.

**Gates:** investigate note → user approve any production `org_type` writes → then verify hub appears.

### Step D — Copy / internal links (light; rides with A+B)

1. Foundation + remote-nonprofit intros (brand: platform, nonprofit jobs, no “job board”).  
2. Optional homepage/composer cue linking those hubs (not side-menu dump).  
3. State pages NY/DC: one-line SEO clarity only if needed (already “Nonprofit jobs in …”).

### Step E — Explicit non-goals

- `/hubs/nonprofit-jobs` URL rename (slug stays `nonprofit`; titles already say nonprofit jobs).  
- Broad “Foundation” name regex for nonprofit or foundation hubs.  
- Social-impact hub without a classifier.  
- Putting mid-tail hubs in the sidemenu.  
- Claiming Idealist SERP #1 from landings alone.

## Success metrics (re-check after merge + landings rebuild)

| Check | Target |
|-------|--------|
| `GET /api/public/landings/hub/foundation` | count ≥ 200, indexable |
| `GET /api/public/landings/hub/remote-nonprofit` | count ≥ 200, indexable |
| `GET /api/public/landings/hub/charity` | still 404 **or** count ≥ 3 with honest members |
| Titles | `Foundation jobs`, `Remote nonprofit jobs` |
| No crawl / no jobs rewrite / no reindex unless asked | |

## Implementation touchpoints

- `docs/architecture/landing-page-contract.md`  
- `apps/backend/app/landings.py` — `hub_membership`, `HUBS`, `INDEX_ON`, `org_count`  
- `apps/frontend/lib/site/landingPaths.ts` — `HUBS`  
- `apps/frontend/lib/site/landings.ts` — titles / discover / stats / brand  
- `apps/frontend/components/site/LandingShell.tsx` + `LandingPageView.tsx`  
- Tests: `apps/backend/tests/test_landings.py`, `apps/frontend/lib/__tests__/landings.test.ts`  
- Docs: this file + `progress-ledger.md` on Done

## Risk notes

- Landings catalog is **in-memory** on Render; after merge, hub counts appear after **crawl finish or process restart** (same lag as J1B).  
- Duplicate-content risk if charity were aliased to nonprofit — avoided by this plan.  
- `remote-nonprofit` is a compound slug; keep label human (`Remote nonprofit`) so default `"{label} jobs"` still reads well if title special-case is forgotten — prefer an explicit title string anyway.
