/**
 * Closing-soon day strip: histogram from discovery `facets.day`, jobs loaded per selected day.
 */

import { SOON_DAYS } from './jobs';

export type ClosingDayGroup = { date: string; count: number; daysLeft: number };

/** Calendar days from visitor today through +SOON_DAYS (inclusive). */
export function soonDayGroupsFromFacets(
  dayFacet: Record<string, number> | undefined,
  todayIso: string,
  soonDays: number = SOON_DAYS,
): ClosingDayGroup[] {
  if (!dayFacet || !todayIso) return [];
  const today = Date.parse(`${todayIso}T00:00:00Z`);
  if (!Number.isFinite(today)) return [];
  const out: ClosingDayGroup[] = [];
  for (const [date, count] of Object.entries(dayFacet)) {
    if (!date || !(count > 0)) continue;
    const t = Date.parse(`${date}T00:00:00Z`);
    if (!Number.isFinite(t)) continue;
    const daysLeft = Math.round((t - today) / 86_400_000);
    if (daysLeft < 0 || daysLeft > soonDays) continue;
    out.push({ date, count, daysLeft });
  }
  return out.sort((a, b) => a.daysLeft - b.daysLeft || a.date.localeCompare(b.date));
}
