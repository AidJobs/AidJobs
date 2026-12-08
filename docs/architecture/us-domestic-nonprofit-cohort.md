# US-domestic nonprofit cohort

**Status:** Implemented with the US SEO website plan (8 December 2026).  
**Purpose:** Make `/hubs/nonprofit` match US-first SEO claims (independent review: do not retitle without membership truth).

## Definition (v1)

A job is in the **US-domestic nonprofit cohort** when all of:

1. `country_iso == US`
2. `org_type` is not `un`
3. The employer is nonprofit-classified: `org_type` in `{ngo, ingo, foundation, charity}`, **or** the organisation name matches nonprofit/NPO/charity patterns

Code: `is_us_domestic_nonprofit` in `apps/backend/app/landings.py` (mirrored in frontend `hubMembership`).

## Consequences

| Surface | Behaviour |
|---------|-----------|
| `/hubs/nonprofit` | Only cohort jobs |
| `/state/{postal}` | Cohort jobs whose `location_raw` encodes that US state |
| `/hubs/un` | UN-system (`org_type == un`), including US duty stations |
| `/hubs/ngo` | Unchanged (ngo/ingo worldwide) |
| `/country/us` | All US-located open jobs (includes UN-in-US); title is not nonprofit-only |

## Known limits

- Many California boards were stored as `ingo`; they still enter the cohort when the job is US-located.
- There is no IRS “domestic HQ” flag yet; overseas postings for a US employer that lack `country_iso=US` stay out.
- Follow-on: org_type hygiene and optional HQ country once Gate 8 organisations are live.

## Crawl / onboard rule (dual-track)

California / US state onboard and description fill beat any new UN source expansion. “UN healthy” means the existing UN careers feed stays scheduled.

## State landings

Routes `/state/{postal}` (for example `/state/ca`) are built from `location_raw` when `country_iso` is US. Indexable at the usual UX-25 threshold (≥5 open roles). Marketing push for a state still waits on org density (California ~100 Live orgs target in the state-coverage strategy); thin states stay noindex until they pass the count gate.
