# Side menu digraphs (collapsed rail)

**Status:** Done. Rail digraphs PR #388 (`229e76df`); language marks + Level icons PR #390 (`f700b568`); facet hint one-liners PR #392 (`aaefce3c`). Contract option-row icon redesign **declined** (user, 7 December 2026: leave as they are).  
**Related:** `public-ux-direction.md` (collapsible side menu); UX-32 slim menu; Package E All open jobs label.

## Problem

On the **collapsed** desktop rail (~64px), Lucide outline icons at ~15px are hard to tell apart. Tooltips help only after hover. Expanded menu already shows full labels.

## Decision (user, 7 December 2026)

- Replace **collapsed-rail** menu glyphs with **two-letter digraphs** (not icons).
- **AJ** for All open jobs — intentional: All Jobs **and** AidJobs.
- Digraphs apply to the **collapsed rail only**. Expanded menu keeps full text labels (icons optional / may stay).
- Brand star stays (not a digraph).
- Theme and accessibility stay **icon controls** at the **bottom** of the rail (footer stick fix is separate).
- **Recent** (UX-32 PR 3): still expanded-only; no digraph on the collapsed rail when it ships.

## Digraph map (locked)

| Rail item | Digraph | Notes |
| --- | --- | --- |
| All open jobs | **AJ** | User strategy; not AO |
| Saved | **SV** | |
| Contract | **CT** | Section pop-out |
| Level | **LV** | Section pop-out |
| Open to | **OT** | Section pop-out |
| Work style | **WS** | Section pop-out |
| Advert language | **LG** | Section pop-out |

## Scope

1. Collapsed `Entry` and `RailSection` show digraph text instead of Lucide icons.
2. Keep existing tooltips / `aria-label` (full name + count).
3. Do **not** change phone drawer (expanded labels).
4. Contract **option** row icons left as they are (optional redesign **declined**, user 7 December 2026).
5. Unit/source test: digraph constants present; collapsed path uses them; AJ / SV / CT / LV / OT / WS / LG.

## Out of scope

- Redesigning expanded menu icons.
- Recent digraph.
- Admin side menu.
- New facet types.

## Working method

Branch + PR; no crawl / jobs write / reindex. Live check: collapsed rail shows digraphs; tooltips still name the control; theme/a11y remain at the bottom; expanded menu unchanged.

## Approve

User approved this plan to build (7 December 2026). Merge the digraph PR at the named head after CI.

## Advert language option marks + Level option icons (7 December 2026)

**Done** (PR #390, `f700b568`). Approved to build the same day.

### Advert language options (not the LG rail mark)

| Language | Mark |
| --- | --- |
| English | En |
| French | Fr |
| Spanish | Es |
| Portuguese | Pt |
| Arabic | Ar |
| Swahili | Sw |
| Amharic | Am |
| German | De |

Shown on option rows (expanded list + collapsed pop-out + phone Filters sheet) via `aj-digraph`. Section rail stays **LG**.

### Level options (not the LV rail mark)

| Level | Icon |
| --- | --- |
| Entry | Sprout |
| Mid-career | TrendingUp |
| Senior | Mountain |
| Leadership | Crown |
| Support staff | HandHelping |

Avoids Internship GraduationCap, Fellowship Award, Contract/All-jobs Briefcase family, Open to Users, Work style House. Section rail stays **LV**.

## Stream close-out (7 December 2026)

- User: F6 stays **note only** (no Level↔Contract UI coupling build); Contract option icons **fine as they are**; docs tidy.
- Facet pop-out body copy removed / Info tips one-liners: PR #392 Done.
- **Recent** remains UX-32 PR 3 (other stream).
