import { hasFlag } from 'country-flag-icons';
import { countryName, isoFromName } from './countries';
import { formatDate } from '../dates';
import type { Facts } from './facts';

export type LocationScope = 'country' | 'global_roster' | 'unlisted';

export type RawJob = {
  id: string;
  title: string;
  org: string;
  location: string | null;
  country_iso: string | null;
  is_remote?: boolean;
  deadline: string | null;
  apply_url: string;
  last_seen_at?: string | null;
  /** Server title facts (W-42); absent only if the payload skipped them. */
  facts?: Facts;
};

export type Job = RawJob & {
  iso: string | null;
  country: string | null;
  place: string | null;
  locationScope: LocationScope;
  daysLeft: number | null;
  seenDaysAgo: number | null;
};

export const SOON_DAYS = 10;
export const STALE_DAYS = 7;
export const OLD_DAYS = 30;

const DAY_MS = 86_400_000;
const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

const EXCLUSION_PAREN = /\(\s*(?:exclud(?:ing|ed)|except|not\s+(?:in|available\s+in))\b[^)]*\)/gi;
const PAREN_GROUP = /\(([^()]*)\)/g;
const MULTI_GLOBAL_CLAUSE = /(?:\+|&|\band\b)\s*(?:international|global(?:ly)?|worldwide)\b/i;
const WORK_QUALIFIER =
  /\b(?:remote|hybrid|on[- ]?site|onsite|home[- ]based|work(?:ing)? from home|wfh|telecommut\w*|virtual|in[- ]?person|flexible)\b/gi;
const REMOTE_RE = /\b(?:remote|home[- ]based|work(?:ing)? from home|wfh|telecommut\w*|virtual|online|anywhere)\b/i;
const GLOBAL_LOCATION_RE =
  /\b(?:global(?:ly)?|worldwide|international|multi[- ]?country|multiple\s+(?:locations?|countries|sites|duty\s+stations?)|various\s+(?:countries|contexts|locations?|sites)|roster|talent\s+pool|region(?:al)?|africa|asia|europe|americas|middle\s+east|caribbean|pacific|latin\s+america|mena|esar|wcar|ecar|eapr|lacr)\b/i;
const TITLE_GLOBAL_ROSTER_RE = /\b(?:global\s+roster|roster|talent\s+pool|global\s+(?:field\s+)?deployment)\b/i;

function matchPartIso(part: string): string | null {
  const trimmed = part.trim();
  if (!trimmed) return null;
  const direct = isoFromName(trimmed);
  if (direct) return direct;
  const stripped = trimmed.replace(WORK_QUALIFIER, ' ').replace(/^[\s\-–—,:/]+|[\s\-–—,:/]+$/g, '');
  if (stripped && stripped !== trimmed) {
    const byStripped = isoFromName(stripped);
    if (byStripped) return byStripped;
  }
  return null;
}

/** Every distinct country ISO code named in a location string (matching backend W-37 rules). */
export function countriesInLocation(location: string | null): string[] {
  if (!location || !location.trim()) return [];
  const cleaned = location.replace(EXCLUSION_PAREN, ' ');
  if (MULTI_GLOBAL_CLAUSE.test(cleaned)) return [];
  const found: string[] = [];
  const add = (iso: string | null) => {
    if (iso && !found.includes(iso)) found.push(iso);
  };
  for (const part of cleaned.split(/[,;/|]/)) {
    const trimmed = part.trim();
    if (!trimmed) continue;
    const direct = matchPartIso(trimmed);
    if (direct) {
      add(direct);
      continue;
    }
    const outer = trimmed.replace(PAREN_GROUP, ' ').trim();
    add(matchPartIso(outer));
    for (const match of trimmed.matchAll(PAREN_GROUP)) {
      add(matchPartIso(match[1]));
    }
  }
  return found;
}

function semicolonEntries(location: string): string[] {
  return location
    .replace(EXCLUSION_PAREN, ' ')
    .split(';')
    .map((s) => s.replace(WORK_QUALIFIER, ' ').replace(/^[\s\-–—,:/]+|[\s\-–—,:/]+$/g, ''))
    .filter(Boolean);
}

/** The country of a location: set only when the location names exactly one country. */
export function isoFromLocation(location: string | null): string | null {
  if (!location || !location.trim()) return null;
  const named = countriesInLocation(location);
  if (named.length !== 1) return null;
  // Semicolon lists separate distinct locations (e.g. "Frankfurt; Berlin; Austria"): do not
  // assign a single country when another semicolon-separated place is unresolved client-side.
  if (location.includes(';')) {
    const entries = semicolonEntries(location);
    if (entries.length >= 2 && entries.some((entry) => countriesInLocation(entry).length === 0)) {
      return null;
    }
  }
  return named[0];
}

/** Classify a job's location scope: placed country, global/roster/remote/multi-country, or unlisted. */
export function classifyLocationScope(
  location: string | null,
  title: string,
  isRemote: boolean,
  iso: string | null,
): LocationScope {
  if (iso) return 'country';
  const text = (location ?? '').trim();
  if (text) {
    if (countriesInLocation(text).length >= 2) return 'global_roster';
    if (text.includes(';') && semicolonEntries(text).length >= 2) return 'global_roster';
    if (GLOBAL_LOCATION_RE.test(text) || REMOTE_RE.test(text)) return 'global_roster';
  }
  if (isRemote) return 'global_roster';
  if (!text && (TITLE_GLOBAL_ROSTER_RE.test(title) || REMOTE_RE.test(title))) return 'global_roster';
  return 'unlisted';
}

/**
 * A calendar day as the UTC midnight of that date, so deadlines ("2026-10-23") and days compare directly.
 * `utcDay` reads the date in UTC, as the server does; `localDay` reads it on the visitor's clock.
 */
export type DayOf = (ms: number) => number;
export const utcDay: DayOf = (ms) => {
  const d = new Date(ms);
  return Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate());
};
export const localDay: DayOf = (ms) => {
  const d = new Date(ms);
  return Date.UTC(d.getFullYear(), d.getMonth(), d.getDate());
};

export function daysUntil(deadline: string | null, today: number): number | null {
  if (!deadline) return null;
  const t = Date.parse(`${deadline}T00:00:00Z`);
  if (Number.isNaN(t)) return null;
  return Math.round((t - today) / DAY_MS);
}

export { formatDate };

export function formatLongDate(iso: string | null): string {
  if (!iso) return '';
  const d = new Date(`${iso}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return '';
  return `${WEEKDAYS[d.getUTCDay()]} ${formatDate(iso)}`;
}

/** `today` and `dayOf` must read the same clock: `utcDay` on the server, `localDay` in the browser. */
export function normaliseJobs(raw: RawJob[], today: number, dayOf: DayOf): Job[] {
  return raw.map((r) => {
    const fromIso = r.country_iso && hasFlag(r.country_iso.toUpperCase()) ? r.country_iso.toUpperCase() : null;
    const iso = fromIso ?? isoFromLocation(r.location);
    const country = countryName(iso);
    let place: string | null = null;
    if (r.location) {
      const parts = r.location.split(',').map((p) => p.trim()).filter(Boolean);
      const unique = parts.filter((p, i) => parts.indexOf(p) === i);
      place = unique.join(', ');
      if (country && iso && place) {
        const named = countriesInLocation(place);
        if (!named.includes(iso)) {
          place = `${place}, ${country}`;
        }
      }
    } else if (country) {
      place = country;
    }
    const isRemote = r.is_remote === true || r.facts?.remote === true;
    const locationScope = classifyLocationScope(r.location, r.title, isRemote, iso);
    const seen = r.last_seen_at ? Date.parse(r.last_seen_at) : NaN;
    const seenDaysAgo = Number.isNaN(seen) ? null : Math.max(0, Math.round((today - dayOf(seen)) / DAY_MS));
    return { ...r, iso, country, place, locationScope, daysLeft: daysUntil(r.deadline, today), seenDaysAgo };
  });
}

export function isOpen(job: Job): boolean {
  return job.daysLeft === null || job.daysLeft >= 0;
}

export function sortByDeadline<T extends Job>(jobs: T[]): T[] {
  return [...jobs].sort((a, b) => {
    if (a.daysLeft !== null && b.daysLeft !== null) return a.daysLeft - b.daysLeft;
    if (a.daysLeft !== null) return -1;
    if (b.daysLeft !== null) return 1;
    return a.title.localeCompare(b.title);
  });
}

/**
 * Recommended order: soonest deadline first, jobs not confirmed for OLD_DAYS last, and
 * never more than two in a row from one organisation while another organisation has jobs left.
 */
export function recommendedOrder<T extends Job>(jobs: T[]): T[] {
  const fresh = sortByDeadline(jobs.filter((j) => j.seenDaysAgo === null || j.seenDaysAgo <= OLD_DAYS));
  const stale = sortByDeadline(jobs.filter((j) => j.seenDaysAgo !== null && j.seenDaysAgo > OLD_DAYS));
  const pool = [...fresh];
  const out: T[] = [];
  while (pool.length) {
    const a = out[out.length - 1];
    const b = out[out.length - 2];
    let i = 0;
    if (a && b && a.org === b.org && pool[0].org === a.org) {
      const other = pool.findIndex((j) => j.org !== a.org);
      if (other > 0) i = other;
    }
    out.push(pool.splice(i, 1)[0]);
  }
  return [...out, ...stale];
}

export function initials(name: string): string {
  const short = name.replace(/\(.*?\)/g, '').trim();
  const words = short.split(/\s+/).filter(Boolean);
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  if (/^[A-Z]{2,}$/.test(words[0])) return words[0].slice(0, 2);
  return (words[0][0] + words[1][0]).toUpperCase();
}

export function countBy<T>(items: T[], key: (item: T) => string | null): Array<[string, number]> {
  const map = new Map<string, number>();
  for (const item of items) {
    const k = key(item);
    if (!k) continue;
    map.set(k, (map.get(k) ?? 0) + 1);
  }
  return [...map.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}

/** Deadline buckets do not overlap, so their counts add up to the total. */
export type DeadlineFilter = 'soon' | 'month' | 'later' | 'none';

export const DEADLINE_LABELS: Record<DeadlineFilter, string> = {
  soon: `Closing within ${SOON_DAYS} days`,
  month: `Closing in ${SOON_DAYS + 1}–30 days`,
  later: 'Closing in more than 30 days',
  none: 'No deadline listed',
};

export function matchesDeadline(job: Job, filter: DeadlineFilter | null): boolean {
  if (!filter) return true;
  if (filter === 'none') return job.daysLeft === null;
  if (job.daysLeft === null) return false;
  if (filter === 'soon') return job.daysLeft <= SOON_DAYS;
  if (filter === 'month') return job.daysLeft > SOON_DAYS && job.daysLeft <= 30;
  return job.daysLeft > 30;
}
