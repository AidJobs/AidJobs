# Landing page contract

**Status:** Approved for build 9 December 2026 (user).  
**Design:** Inherit existing landing + SideMenu chrome — no new visual identity.  
**Related:** `j2-mid-tail-landings-plan.md`, `us-domestic-nonprofit-cohort.md`, `brand-positioning.md`.

## Purpose

Every public landing (hub, country, state, org, sector, function, role) uses one automatic shell so search landers get AidJobs platform signal, honest SEO copy, live stats, and a path into Search with AI — without hand-building each page.

Job **detail** leaves stay without the landing sidemenu.

## Automatic lifecycle

| Gate | Rule |
|------|------|
| Appear in catalog / URL | Open jobs in bucket **≥ 1** |
| Indexable + sitemap | Open jobs in bucket **≥ 3** (`INDEX_ON`) |
| Membership | Kind-specific rules in `hub_membership` / catalog builders; new hubs appear when rules match |

No per-keyword one-off pages. New mid-tails = new membership (+ label/title), same shell.

## Shell (every landing)

1. **Eyebrow** — kind label (Hub, Country, …) — existing.  
2. **H1 / document title** — keyword-first `{phrase} jobs | AidJobs` (existing pattern; special-cases for Nonprofit, UN, US country, Foundation, Remote nonprofit).  
3. **Brand line** (global, all landings):  
   `AidJobs — AI hiring platform for nonprofit and international development talent.`  
4. **Discover line** — kind-aware (not identical on every page):  
   - Nonprofit / US country / state: charities, foundations, community organisations, international development (and UN where the page is UN or international-development).  
   - Other hubs/sectors/functions/roles/orgs: accurate to that bucket.  
5. **Stats:** `{N} open roles · {M} organisations` — live; **no** “from employers’ own sites.”  
6. **CTA:** primary “Search with AI” → home/composer; keep share + browse affordances in existing toolbar styles.  
7. **Sidemenu** (including org landings): existing `SideMenu` — Search with AI, All open roles, Saved, Recent, About / theme / accessibility (footer controls already on the menu). No UN/intl hub dump in chrome.  
8. **List + cap** — existing capped job list + “showing N most recently seen” when truncated.  
9. **Disclaimer** — confirm with the employer before applying (wording must allow future paying employers; do not claim catalogue is only scraped careers pages).

## J2 hubs (same contract)

| Slug | Label | Membership |
|------|--------|------------|
| `foundation` | Foundation | `org_type == foundation` |
| `remote-nonprofit` | Remote nonprofit | `is_remote` ∧ `is_us_domestic_nonprofit` |

Titles: `Foundation jobs | AidJobs`, `Remote nonprofit jobs | AidJobs`.  
Philanthropy → copy on foundation discover line. Charity → copy on nonprofit/US (no empty charity page).

## Out of scope

- Redesign / new UX identity  
- Job-detail sidemenu  
- Forcing US copy onto UN/humanitarian/global pages  
- Broad “Foundation” name regex for hubs  
- Production crawl / reindex unless separately asked  

## Build plan (this PR)

1. Docs: this contract + J2 plan status.  
2. Backend: `INDEX_ON = 3`; `org_count` on catalog/detail; `foundation` + `remote-nonprofit` in `HUBS` / `hub_membership` (`is_remote`); tests.  
3. Frontend: HUBS + titles/intros/descriptions; map `org_count`; Landing shell with existing SideMenu; soften disclaimer; composer hub parity; `?saved=1` on home for Saved deep link; tests.  
4. Ledger record; PR.
