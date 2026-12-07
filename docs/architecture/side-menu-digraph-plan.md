# Side menu digraphs (collapsed rail)

**Status:** Done (PR #388, `229e76df`). Follow-on: language option marks + distinct Level icons (Building).  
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
4. Do **not** change Contract **option** row icons inside the pop-out in this step (optional follow-on).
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

**Approved to build** (user, 7 December 2026).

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
