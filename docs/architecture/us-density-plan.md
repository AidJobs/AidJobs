# J1 — US density plan

**Status:** Plan for approval (investigate Done 9 December 2026).  
**Depends on:** J5 US-share measure (Done, same day).  
**Out of scope until separately asked:** production crawl, jobs-table writes, search reindex.

## Goal

Raise the **US-domestic nonprofit cohort** (`is_us_domestic_nonprofit` → `/hubs/nonprofit`) and state-landing density, without pulling UN/global catalogue into the hub.

## J5 baseline (production, read-only, 9 December 2026)

| Metric | Count | Notes |
|--------|------:|-------|
| Catalogue open roles | 2,029 | discovery `open_count` |
| Orgs with ≥1 open role | 98 | discovery org facet / landings org entries |
| US-located (`country_iso=US`) | 545 | 26.9% of catalogue |
| US domestic nonprofit cohort | **373 jobs / 49 orgs** | 18.4%; hub `/hubs/nonprofit` |
| Cohort mix | 346 `ingo` + 27 `foundation` | |
| UN/UNICEF among US-located | 87 | stays on `/hubs/un`, not nonprofit hub |
| State landings (count ≥1) | 9 states / 75 jobs | CA 44, VA 9, DC 7, NY 6, … |
| Hygiene leak | **85 jobs / 7 orgs** | blank `org_type`; outside hub |

**Leak orgs (blank `org_type`, US open roles outside hub):** Clinton Foundation; Evidence Action; GiveDirectly; GiveWell; Médecins Sans Frontières USA (MSF USA); Winrock International; World Relief.

## Definition reminder

From `us-domestic-nonprofit-cohort.md`: cohort = US + not `un` + nonprofit-classified (`org_type` in `{ngo,ingo,foundation,charity}` **or** name matches nonprofit/NPO/charity patterns). Name patterns do **not** treat “Foundation” alone as enough — so Clinton Foundation with blank type stays out.

## Recommendation (locked in this plan)

1. **Fix `sources.org_type` for the seven leak orgs** (source of truth). Do **not** broaden `_nonprofit_classified` with a global “Foundation” name rule (false-positive risk, e.g. advocacy “\* Legal Foundation”).
2. Keep growing density via the **existing USA state stream** (CA wave 3 / Earthjustice Jobvite / next state), already running under separate approvals — J1 tracks cohort impact, does not replace those gate approvals.
3. Treat the **75 vs 545 state-slug gap** as a **follow-on engineering spike** (parser / eligibility), not part of the first J1 build PR. Inventory grows via onboard + org_type; state URLs need better `location_raw` → postal slug.

### Proposed `org_type` mapping (validate in admin before write)

| Organisation | Proposed `org_type` |
|--------------|---------------------|
| Clinton Foundation | `foundation` |
| Evidence Action | `ingo` |
| GiveDirectly | `ingo` |
| GiveWell | `foundation` |
| Médecins Sans Frontières USA (MSF USA) | `ingo` |
| Winrock International | `ingo` |
| World Relief | `ingo` |

**Expected lift if all 85 US open roles enter the hub:** about **373 → ~458 jobs**, **49 → ~56 orgs** (upper bound; re-measure after write).

## Ordered steps

### Step A — Record J5 (docs)

Ledger entry with the scorecard above. No production write.

**Gate:** merge approval for the docs PR that carries this plan + ledger note.

### Step B — org_type hygiene (production metadata)

1. Read-only: for each of the seven sources, confirm `source_id`, current `org_type` (blank), Live status, US open count.
2. Signed-in admin (or approved one-off `sources` UPDATE as `application DB role` after the usual backup/dry-run pattern if admin UI cannot set type): set types per table above.
3. Re-run J5 read-only measure; confirm leak ≈ 0 and UN-on-US still ~87.

**Gates:** plan approve (this document) → production write approve (names the seven sources) → verify.

**Not included:** crawl, jobs rewrite, reindex (landings rebuild on backend should pick up `org_type` on next catalog refresh; if hub count lags, note in verify and ask before any reindex).

### Step C — Density via state stream (parallel track; separate per-wave approvals)

Already in ledger as USA state stream:

1. CA discovery wave 3 (from remaining Tier A / candidates after wave 2; skips unchanged).
2. Earthjustice Jobvite allowlist / probe when held row is released.
3. Next state after CA (per `us-state-coverage-strategy.md` and ledger — prefer VA/DC/NY band already thin on sitemap).

Each wave keeps existing cool-down → probe → pending → activate → first crawl approvals. J1 only records cohort deltas after each Done wave.

### Step D — Optional later (not this PR)

- State-slug enrichment spike (why `/state/pa` 404 while PA text appears on hub cards).
- Onboard form: require `org_type` for US nonprofit sources; monthly null-type report.
- Hub/state copy SEO (brand-positioning rules).

## Success metrics (re-measure with J5 method)

| Metric | Baseline | Near-term target after Step B |
|--------|----------|-------------------------------|
| Cohort jobs | 373 | ≥450 |
| Cohort orgs | 49 | ≥55 |
| Blank-`org_type` US leak jobs | 85 | 0 |
| State landings | 9 / 75 jobs | track only until Step D |

## Explicit non-goals for this plan’s build

- Expanding name regex for “Foundation”
- Merging UN US duty stations into `/hubs/nonprofit`
- Claiming Idealist parity until inventory is re-measured after several density waves
