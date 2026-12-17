# US-domestic nonprofit cohort

**Status:** T2-05 Slice D — verified EIN rule (17 December 2026).  
**Purpose:** Make `/hubs/nonprofit` match US-first SEO claims (independent review: do not retitle without membership truth).

## Definition (Slice D)

A job is in the **US-domestic nonprofit cohort** when all of:

1. `country_iso == US`
2. `org_type` is not `un`
3. The employer has a **verified EIN match**: stored `organisations.ein` present and `organisations.excluded_reason` is null (D-5 / 501(c)(3) eligible)

Code: `organisation_ein_verified` / `is_us_domestic_nonprofit` in `contracts/us_nonprofit_cohort.py`, used by `app/landings.py` (mirrored in frontend `hubMembership` via public `ein_verified` boolean only — no EIN value on cards). Soft `org_type` / name patterns do **not** claim nonprofit for hubs or D-3 counts. Labelling: verified match or say nothing (no “unverified” / “not stated” strip).

## Consequences

| Surface | Behaviour |
|---------|-----------|
| `/hubs/nonprofit` | Only cohort jobs |
| `/state/{postal}` | Cohort jobs whose stored `us_state` encodes that US state |
| `/hubs/un` | UN-system (`org_type == un`), including US duty stations |
| `/hubs/ngo` | Unchanged (ngo/ingo worldwide; not an EIN claim) |
| `/country/us` | All US-located open jobs (includes UN-in-US); title is not nonprofit-only |

## Known limits

- Jobs with NULL `organisation_id` or unmatched EIN stay out of the nonprofit hub until T2-13 / further matching.
- There is no IRS “domestic HQ” flag yet; overseas postings for a US employer that lack `country_iso=US` stay out.
- Museums / media / institutes stay in when 501(c)(3) with no `excluded_reason`; universities / hospitals stay out via `excluded_reason`.

## Crawl / onboard rule (dual-track)

California / US state onboard and description fill beat any new UN source expansion. “UN healthy” means the existing UN careers feed stays scheduled.

## State landings

Routes `/state/{postal}` (for example `/state/ca`) are built from stored `jobs.us_state` when `country_iso` is US and the job is in the EIN-verified cohort. Indexable at the usual UX-25 threshold (≥5 open roles). Marketing push for a state still waits on org density (California ~100 Live orgs target in the state-coverage strategy); thin states stay noindex until they pass the count gate.
