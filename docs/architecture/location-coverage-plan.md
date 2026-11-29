# Location coverage: a worldwide country, city and region lookup

**Status:** plan approved by the user on 29 November 2026, with one addition (section 5a, renamed and former names). The addition needs the user's confirmation before the build starts. No code changes are part of this document. Merging this document needs its own approval naming the head commit.

**Owner:** the agent, at the user's request. **Follows:** the location-quality work (PR #227, merged at `d89bb7d`; backfill recorded in PR #229).

## 1. Goal

A job whose location names a country, city, or region should get that country, whether or not AidJobs has crawled jobs there before. Today the offline lookup knows about 670 cities and 310 regions, drawn from the places already seen. The goal is worldwide coverage of the places an employer is likely to publish, without guessing.

## 2. What exists today (Repository)

- `apps/backend/contracts/countries.py`: 254 country codes with their names, 53 aliases, and the rule that a location naming several countries stores no single country.
- `apps/backend/contracts/places.py`: 672 unambiguous cities, 314 subdivisions, 246 US places, 25 unique US state codes, and 58 ambiguous names that are never placed.
- The public site keeps a copy of the country table; `tests/test_countries.py` fails if the two differ.

## 3. Measured, read-only (Verified, 29 November 2026)

Datasets: Natural Earth 1:10m, version 5.1.x, downloaded from its public server. Nothing was written to the repository or to production.

| Measure | Result |
|---|---|
| Populated places | 7,342 points, 225 country codes |
| States and provinces (admin 1) | 4,596 regions, 241 country codes |
| Country file, default | 258 features; no code for France, Taiwan, Kosovo, or the overseas departments as separate codes |
| Country file, ISO point of view | 249 features, 248 codes; France's main code is empty, and it is held in the backup field `ISO_A2_EH`; Taiwan as `CN-TW`; Kosovo missing; overseas departments as `FR-971` to `FR-976` |
| Our 672 cities found by name | local name only 78%; plus English name 83%; plus ASCII name 89%; plus alternate names 90% |
| Names shared by more than one country | 137 with the local name only; 174 with the three name fields (these stay unplaced under the existing rule) |
| Table size | about 100 KB for the place names, three fields |

Cities still missing after the name fields are mostly historic or alternative spellings (Bombay, Calcutta, Bangalore, Berne, Geneva, The Hague, Mexico City's Spanish name), and small US towns such as Garden Grove and Carol Stream. The US fallback already covers many of those.

## 4. Data source

**Recommended: Natural Earth only.** Its data is in the public domain, and no attribution is required (crediting it is welcome). It has 7,342 places, 4,596 regions, and a country file with an ISO point-of-view option.

**Not chosen for now: GeoNames.** It has far more towns, but it is licensed under Creative Commons Attribution, which requires a credit and a link on the site, and it has more names shared between countries. We would add it only if the coverage test below shows gaps that matter.

## 5. Design

1. **A build script,** `scripts/build_location_table.py`. It reads the pinned Natural Earth files (their versions and checksums recorded in the script), and writes one generated table with a header that names the source and version. The crawl never fetches anything.
2. **Countries:** the ISO point-of-view file. Manual fixes, each with a test:
   - France: read the `ISO_A2_EH` field when `ISO_A2` is empty.
   - Taiwan: map `CN-TW` to `TW`.
   - Kosovo: add `XK`.
   - Overseas departments: map `FR-971` to `GP`, `FR-972` to `MQ`, `FR-973` to `GF`, `FR-974` to `RE`, `FR-976` to `YT`.
   - Ascension, the Canary Islands, Tristan da Cunha, and the EU stay as they are in our table.
3. **Names:** the local name, English name, ASCII name, and alternate names, each split on the separator Natural Earth uses in the alternate-names field (to be checked in the build; the measurement split on `|`, which needs confirming).
4. **Ambiguity rule, unchanged:** a name that belongs to more than one country is never placed. The build fails if a name is listed for two countries without being marked ambiguous.
5. **Precedence:**
   - A country named in the text wins.
   - A city or place match comes next, then a region.
   - If two matches point to different countries, nothing is placed.
6. **Public site: no copy.** The public site shows the country and city the backend stored, and it does not parse location text, so the table is not copied to it (decided 29 November 2026, on the agent's recommendation and the user's approval). If the site ever needs to parse locations, that is a separate plan, built from the backend's tested logic.
7. **Lookup speed:** each name is a dictionary key, built once per process.

## 5a. Renamed and former names (addition of 29 November 2026)

**Why.** Jobs still use old names: Bombay (now Mumbai), Madras (now Chennai), Bangalore (now Bengaluru), Calcutta (now Kolkata), Saigon, Rangoon, Constantinople, Leopoldville, Dacca, Kiev. The current data does not cover them.

**Measured (Verified, read-only, 29 November 2026).** Of about 45 former names tested against the Natural Earth data, 4 appear in its alternate-name fields (Poona, Baroda, Danzig, São Paulo). Most of the rest are missing, so Natural Earth cannot be the source for renamed places. Some former names are also current names elsewhere (Salisbury, Canton, Bulawayo, Hanoi, and others), so a former name can never be placed on its own.

**Tamil Nadu.** Tamil Nadu is a state; Chennai is its capital (Madras was Chennai's former name). A job naming "Tamil Nadu" gets India as its country, as the region rule does now; a job naming Chennai, Madras, or Chennai's former names gets India.

**Plan.**
1. **Source:** Wikidata (structured data under CC0; checked on its licensing page, 29 November 2026). Former and official names, with their end dates, are read once, by a query, into the build's input. Each former name is attached to the current place it became, with that place's ISO country code. The raw query results are not committed; only the generated table is.
2. **Attach only with the country known.** A former name is placed only when the text also names the country. A former name is never placed on its own, so a name that is also a current name elsewhere (Salisbury, Canton) is safe.
3. **Precedence:** a current name is matched first; a former name is used only when no current name matches.
4. **Spelling audit.** Our current table has spellings that Natural Earth writes differently (Berne is Bern; Brussel and Bruxelles are Brussels; Geneve is Geneva; Den Haag and The Hague are one city). The build lists every spelling it changes, for review.
5. **Dry-run check on production** (step 4 of section 7) lists renamed-place matches separately, so they can be reviewed as a group.

**Tests.** Each renamed pair in section 5a placed in its country; a former name alone placed nowhere; Salisbury placed nowhere without the country named; Tamil Nadu gives India; Chennai and Madras give India; every spelling change in the audit list has a test.

## 6. Tests

- Every country code in the table is one we store, and every code we store appears in it (or is one of the listed special cases).
- Each manual fix above, with a test.
- Sample cities and regions from every continent, including the aid-hub cities already in the probe (Lagos, Goma, Kabul, Juba, Maiduguri, Port Harcourt, Kinshasa).
- Ambiguous names stay unplaced: "Western", "Victoria", "Santa Cruz", "La Paz", "Santiago", and "Georgia".
- "Georgia" the country and "Georgia" the US state are not confused.
- No name maps to two countries.
- Lookup time on a long list of locations.
## 7. Steps and approvals

Each step needs its own approval, as in the progress ledger.

1. **Plan approval:** this document. The user approves, or sends back changes.
2. **Build:** one pull request with the build script, the generated table, and the tests. No public-site copy (decided 29 November 2026). Independent code review, then fixes.
3. **Merge:** the user approves the merge naming the head commit.
4. **Dry-run on production:** read-only, through `aidjobs_readonly`. It counts the rows that would change, with examples, before anything is written. The user reviews the list.
5. **Backfill:** only with the user's approval, after a backup, using the existing backfill script's rules (the `aidjobs_app` role, one transaction, dry-run first).
6. **Live check:** after the deploy, the next crawls are checked read-only, and the result is recorded.

## 8. Risks

- **Wrong placement from a shared name.** Mitigated by the ambiguity rule and its test. Residual risk: a name that is unique in the data but means something else in an employer's text (for example a place named after a person). The dry-run in step 4 shows examples for review.
- **Data errors in the source.** Pinned by version and checksum; the table records its version.
- **Overseas-department mapping errors.** Covered by the manual fixes and their tests.
- **Public site size.** Not applicable: no copy of the table is shipped to the public site (decided 29 November 2026).
- **More unplaced jobs.** The names shared by several countries stay unplaced by design (174 names under the three-field match).

## 9. Decisions for the user

| Decision | Recommendation | Why |
|---|---|---|
| Data source | Natural Earth only | Public domain, small, and enough for capitals, regions, and major cities |
| Commit the generated table, or fetch at build time | Commit it | Reviewable, and the build needs no network |
| Match on alternate names too | Yes | 90% of our current cities, against 78% today |
| Backfill after the build | Yes, after the dry-run and your approval | Fixes the existing rows as well as new crawls |
| Public site copy of the table | No (decided 29 November 2026, the user's approval of the agent's recommendation) | The site shows the stored country and city and does not parse location text; a copy would add about 151 KB of data and a second parser to keep in step |
| Former names (Bombay, Madras, Bangalore) with a current name from Wikidata (CC0) | Yes, placed only when the text also names the country | A bare "Bombay" is missed, but a shared old name such as Salisbury or Canton is never misplaced |

## 10. Not in scope

- GeoNames, unless the dry-run in step 4 shows a gap that matters.
- Postal codes and coordinates.
- Adding places one by one by hand.
- Changing the rule that a city is never guessed from the text alone.
