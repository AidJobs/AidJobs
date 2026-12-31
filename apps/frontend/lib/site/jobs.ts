import { hasFlag } from 'country-flag-icons';
import { COUNTRY_NAMES, countryName, isoFromName, nameKey } from './countries';
import { ISO3_TO_ISO2 } from './iso3';
import { formatDate } from '../dates';
import type { Facts } from './facts';

/** Where a job sits in the Country filter when it has no single country ISO. */
export type LocationScope =
  | 'country'
  | 'global_roster'
  | 'other_places'
  | 'unlisted';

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
  /** Earlier of posted_on and the first-seen day; used by Recommended for undated jobs. */
  listed_on?: string | null;
  /** Roster-like title; undated matches sit below other undated jobs in Recommended. */
  roster_like?: boolean;
  /** Source org type (UN / NGO / …) for hub membership in the composer. */
  org_type?: string | null;
  /** Verified EIN on the organisation (boolean only; no EIN value on the public card). */
  ein_verified?: boolean;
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
const GLOBAL_LOCATION_RE =
  /\b(?:global(?:ly)?|worldwide|international|multi[- ]?country|multiple\s+(?:locations?|countries|sites|duty\s+stations?)|various\s+(?:countries|contexts|locations?|sites)|roster|talent\s+pool|region(?:al)?|africa|asia|europe(?:an)?|americas|middle\s+east|caribbean|pacific|latin\s+america|mena|esar|wcar|ecar|eapr|lacr|countries?\s+of\s+operations?)\b/i;
const TITLE_GLOBAL_ROSTER_RE = /\b(?:global\s+roster|roster|talent\s+pool|global\s+(?:field\s+)?deployment)\b/i;
const OFFICE_PREFIX = /^(?:(?:hq|fo)(?:\s+|-)|(?:field\s+office|country\s+office|area\s+office)\s+)/i;
const OFFICE_SUFFIX = /\s+(?:hq|head\s+office)\s*$/i;
const US_ATS_CITY = /^US-([A-Z]{2})-(.+)$/;
const ISO2_CITY = /^([A-Z]{2})-([A-Z][a-z]+(?:[ '][A-Za-z][a-z]*)*)$/;
const ISO3_OTHER_CITIES = /^([A-Za-z]{3})\s*[-–—]\s*Other(?:\s+cities)?\s*$/i;
/** US state postal codes — bare ISO-2 must not resolve when it collides with these. */
const US_STATE_CODES = new Set([
  'AK', 'AL', 'AR', 'AZ', 'CA', 'CO', 'CT', 'DC', 'DE', 'FL', 'GA', 'HI', 'IA', 'ID', 'IL', 'IN',
  'KS', 'KY', 'LA', 'MA', 'MD', 'ME', 'MI', 'MN', 'MO', 'MS', 'MT', 'NC', 'ND', 'NE', 'NH', 'NJ',
  'NM', 'NV', 'NY', 'OH', 'OK', 'OR', 'PA', 'RI', 'SC', 'SD', 'TN', 'TX', 'UT', 'VA', 'VT', 'WA',
  'WI', 'WV', 'WY',
]);
/** Office tokens / Saint-Arabic prefixes that are also ISO-2; never bare / ISO2-City. */
const ISO2_CITY_BLOCKED = new Set(['FO', 'ST', 'AD', 'AS', 'AT', 'NA']);
const INVERTED_RE =
  /^(?:democratic|islamic|united|plurinational|bolivarian|federated|federal|people's|republic|kingdom|state|states|former)\b|\bof(?: the)?$/;
const AMBIGUOUS_ALONE = new Set(['congo']);
const NEGATION_PREFIX = new Set(['non', 'ex', 'anti', 'outside', 'pre', 'post', 'pan', 'sub', 'trans']);
const GEORGIA_US_CITIES = new Set([
  'albany',
  'alpharetta',
  'athens',
  'atlanta',
  'augusta',
  'columbus',
  'decatur',
  'duluth',
  'gainesville',
  'johns creek',
  'kennesaw',
  'lawrenceville',
  'macon',
  'marietta',
  'roswell',
  'sandy springs',
  'savannah',
  'smyrna',
  'stone mountain',
  'valdosta',
  'warner robins',
]);

function stripQualifiers(text: string): string {
  return text.replace(WORK_QUALIFIER, ' ').replace(/^[\s\-–—,:/]+|[\s\-–—,:/]+$/g, '');
}

function stripOfficeSuffixes(text: string): string {
  const parts = text
    .split(',')
    .map((part) => part.trim())
    .filter(Boolean);
  if (parts.length < 2) return text;
  return parts
    .map((part) => {
      const stripped = part.replace(OFFICE_SUFFIX, '').trim();
      return stripped || part;
    })
    .join(', ');
}

function expandCodeFormSegment(segment: string): string {
  const text = segment.trim();
  if (!text) return text;
  const usAts = text.match(US_ATS_CITY);
  if (usAts && US_STATE_CODES.has(usAts[1])) {
    const city = usAts[2].trim();
    if (city) return `${city}, ${usAts[1]}, United States`;
  }
  const iso2City = text.match(ISO2_CITY);
  if (iso2City) {
    const code = iso2City[1];
    const city = iso2City[2].trim();
    if (
      city
      && code in COUNTRY_NAMES
      && !US_STATE_CODES.has(code)
      && !ISO2_CITY_BLOCKED.has(code)
    ) {
      const named = countryName(code);
      if (named) return `${city}, ${named}`;
    }
  }
  return text;
}

/** Mirror of backend `normalise_location_text`: office prefixes/suffixes, ATS and ISO-2 city forms, ISO-3 Other cities. */
export function normaliseLocationText(location: string): string {
  let text = location.trim();
  if (!text) return text;
  while (true) {
    const stripped = text.replace(OFFICE_PREFIX, '').trim();
    if (stripped === text) break;
    text = stripped;
  }
  const parts = text.split(',').map((part) => part.trim()).filter(Boolean);
  if (parts.length > 0) {
    const placeLike = parts.filter((part) => stripQualifiers(part));
    text =
      placeLike.length <= 1
        ? parts.map(expandCodeFormSegment).join(', ')
        : parts.join(', ');
  }
  const other = text.match(ISO3_OTHER_CITIES);
  if (other) {
    const iso2 = ISO3_TO_ISO2[other[1].toUpperCase()];
    const named = iso2 ? countryName(iso2) : null;
    if (named) return named;
  }
  return stripOfficeSuffixes(text);
}

function splitOutsideParens(text: string, seps: string): string[] {
  const parts: string[] = [];
  let buf = '';
  let depth = 0;
  for (const ch of text) {
    if (ch === '(') {
      depth += 1;
      buf += ch;
    } else if (ch === ')') {
      depth = Math.max(0, depth - 1);
      buf += ch;
    } else if (depth === 0 && seps.includes(ch)) {
      parts.push(buf);
      buf = '';
    } else {
      buf += ch;
    }
  }
  parts.push(buf);
  return parts;
}

function invertedHalf(text: string): string | null {
  if (!text || isoFromName(text) !== null) return null;
  let key = nameKey(text);
  key = key.replace(/\bdem\.?\s*rep\b\.?(?:\s+of(?:\s+the)?)?/g, 'democratic republic of the');
  key = key.replace(/\brep\b\.?/g, 'republic of');
  return INVERTED_RE.test(key) ? key : null;
}

function appendUnique(target: string[], codes: string[]): void {
  for (const code of codes) {
    if (code && !target.includes(code)) target.push(code);
  }
}

function matchSegmentIsos(part: string): string[] {
  const trimmed = part.trim();
  if (!trimmed) return [];
  const direct = isoFromName(trimmed);
  if (direct) return [direct];
  const stripped = stripQualifiers(trimmed);
  if (stripped && stripped !== trimmed) {
    const byStripped = isoFromName(stripped);
    if (byStripped) return [byStripped];
  }
  // Bare ISO-2 is handled only for whole-location tokens in countriesInPlainEntry.
  const dashIdx = trimmed.lastIndexOf('-');
  if (dashIdx > 0) {
    const head = trimmed.slice(0, dashIdx);
    const tail = trimmed.slice(dashIdx + 1);
    const headKey = nameKey(head);
    const headIso = isoFromName(head);
    const tailIso = isoFromName(tail) ?? isoFromName(stripQualifiers(tail));
    if (headIso && tailIso) {
      return headIso === tailIso ? [headIso] : [headIso, tailIso];
    }
    if (!headIso && tailIso && !NEGATION_PREFIX.has(headKey)) {
      return [tailIso];
    }
  }
  return [];
}

function countriesInPlainEntry(entry: string): string[] {
  const text = entry.trim();
  if (!text) return [];
  const direct = isoFromName(text);
  if (direct) return [direct];
  const parts = text
    .split(',')
    .map((p) => p.trim())
    .filter(Boolean);
  if (parts.length === 0) return [];
  // Whole-location bare uppercase ISO-2 only (e.g. "ET", "SA"). Never AL/CA/GA/FO/NA/…
  if (parts.length === 1) {
    const bare = stripQualifiers(parts[0]) || parts[0].trim();
    if (
      /^[A-Z]{2}$/.test(bare)
      && bare in COUNTRY_NAMES
      && !US_STATE_CODES.has(bare)
      && !ISO2_CITY_BLOCKED.has(bare)
    ) {
      return [bare];
    }
  }
  const placeLike = parts.filter((part) => stripQualifiers(part));
  if (
    placeLike.length > 1
    && parts.some((part) => US_ATS_CITY.test(part) || ISO2_CITY.test(part))
  ) {
    return [];
  }
  const hasExplicitUs = parts.some((p) => {
    const isos = matchSegmentIsos(p);
    return isos.length === 1 && isos[0] === 'US';
  });
  const found: string[] = [];
  let i = 0;
  while (i < parts.length) {
    const part = parts[i];
    const half = i + 1 < parts.length ? invertedHalf(parts[i + 1]) : null;
    const joined = half ? isoFromName(`${half} ${part}`) ?? isoFromName(`${part} (${half})`) : null;
    if (joined) {
      appendUnique(found, [joined]);
      i += 2;
      continue;
    }
    if (half && AMBIGUOUS_ALONE.has(nameKey(part))) {
      i += 2;
      continue;
    }
    if (nameKey(part) === 'georgia' && (hasExplicitUs || (i > 0 && GEORGIA_US_CITIES.has(nameKey(parts[i - 1]))))) {
      appendUnique(found, ['US']);
      i += 1;
      continue;
    }
    appendUnique(found, matchSegmentIsos(part));
    i += 1;
  }
  return found;
}

function countriesInEntry(entry: string): string[] {
  const text = entry.trim();
  if (!text) return [];
  const direct = isoFromName(text);
  if (direct) return [direct];
  const inners = [...text.matchAll(PAREN_GROUP)].map((m) => m[1].trim()).filter(Boolean);
  if (inners.length === 0) return countriesInPlainEntry(text);
  const outerRaw = text.replace(PAREN_GROUP, ' ').trim();
  const outerWasCode = US_ATS_CITY.test(outerRaw) || ISO2_CITY.test(outerRaw);
  const outer = expandCodeFormSegment(outerRaw);
  const innerIsos: string[] = [];
  let innerPlaceLike = false;
  for (const inner of inners) {
    for (const sub of splitOutsideParens(inner, ';/|')) {
      if (stripQualifiers(sub)) innerPlaceLike = true;
      appendUnique(innerIsos, countriesInPlainEntry(expandCodeFormSegment(sub.trim())));
    }
  }
  if (nameKey(outer) === 'georgia' && innerIsos.length === 1 && innerIsos[0] === 'US') {
    return ['US'];
  }
  const found: string[] = [];
  for (const sub of splitOutsideParens(outer, ';/|')) {
    appendUnique(found, countriesInPlainEntry(sub));
  }
  // Without a place table, unresolved paren places beside a code form must not collapse
  // to the code-form country alone (e.g. "ET-Gode (Nairobi)").
  if (
    outerWasCode
    && innerPlaceLike
    && (found.length !== 1 || innerIsos.some((iso) => iso !== found[0]) || innerIsos.length === 0)
  ) {
    return [];
  }
  appendUnique(found, innerIsos);
  return found;
}

/** Every distinct country ISO code named in a location string (matching backend W-37 rules). */
export function countriesInLocation(location: string | null): string[] {
  if (!location || !location.trim()) return [];
  const cleaned = location.replace(EXCLUSION_PAREN, ' ');
  if (MULTI_GLOBAL_CLAUSE.test(cleaned)) return [];
  const found: string[] = [];
  for (const entry of splitOutsideParens(cleaned, ';/|')) {
    appendUnique(found, countriesInEntry(normaliseLocationText(entry)));
  }
  return found;
}

function semicolonEntries(location: string): string[] {
  return splitOutsideParens(location.replace(EXCLUSION_PAREN, ' '), ';')
    .map((s) => stripQualifiers(s))
    .filter(Boolean);
}

/** The country of a location: set only when the location names exactly one country. */
export function isoFromLocation(location: string | null): string | null {
  if (!location || !location.trim()) return null;
  const named = countriesInLocation(location);
  if (named.length !== 1) return null;
  // Semicolon lists separate distinct locations (e.g. "Frankfurt; Berlin; Austria"): do not
  // assign a single country when another semicolon-separated place is unresolved client-side.
  const entries = semicolonEntries(location);
  if (entries.length >= 2 && entries.some((entry) => countriesInLocation(entry).length === 0)) {
    return null;
  }
  return named[0];
}

/** Blank or non-place tokens that must not sit in "Other places". */
export function isBlankOrJunkLocation(location: string | null | undefined): boolean {
  const text = (location ?? '').trim();
  if (!text) return true;
  const key = text.toLowerCase().replace(/\s+/g, ' ');
  return (
    key === 'other' ||
    key === 'n/a' ||
    key === 'na' ||
    key === 'tbd' ||
    key === 'unknown' ||
    key === 'city, country' ||
    key === 'location' ||
    key === 'locations'
  );
}

/**
 * Classify a job for the Country (place) filter.
 * Remote / home-based is **not** a place bucket — use `isRemoteModality` for the single Remote filter.
 * Place text that is only remote wording is stripped; with no country left the job is `unlisted`.
 * A trusted country stays `country` even when the job is also remote-by-modality.
 */
export function classifyLocationScope(
  location: string | null,
  title: string,
  iso: string | null,
): LocationScope {
  if (iso) return 'country';
  // Strip remote/hybrid/on-site qualifiers so "Remote" alone is not treated as a place name,
  // and so GLOBAL_LOCATION_RE's "remote" token cannot pull pure-remote rows into global_roster.
  const text = stripQualifiers((location ?? '').trim());
  if (text) {
    if (countriesInLocation(text).length >= 2) return 'global_roster';
    if (semicolonEntries(text).length >= 2) return 'global_roster';
    if (GLOBAL_LOCATION_RE.test(text)) return 'global_roster';
    if (!isBlankOrJunkLocation(text)) return 'other_places';
    return 'unlisted';
  }
  if (TITLE_GLOBAL_ROSTER_RE.test(title)) return 'global_roster';
  return 'unlisted';
}

/** Work style facet label — the only Remote count on the public site. */
/** One Work style bucket: remote, home-based, and hybrid (home-based never dropped). */
export const WORK_STYLE_REMOTE_LABEL = 'Remote / home-based / hybrid';

/** Short place-line / chip marker when modality label is absent. */
export const REMOTE_PLACE_MARK = 'Remote';

/**
 * Single Work style signal for filters, list, and detail: stored flag or title facts.
 * Covers remote, home-based, and hybrid. Independent of Country/place.
 */
export function isRemoteModality(job: {
  is_remote?: boolean;
  facts?: { remote?: boolean; modality?: string | null } | null;
}): boolean {
  return job.is_remote === true || job.facts?.remote === true;
}

/** Chip / place-line label: prefer server modality; else Remote. */
export function workModalityLabel(job: {
  is_remote?: boolean;
  facts?: { remote?: boolean; modality?: string | null } | null;
}): string | null {
  if (!isRemoteModality(job)) return null;
  const label = job.facts?.modality?.trim();
  return label || REMOTE_PLACE_MARK;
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
    const locationScope = classifyLocationScope(r.location, r.title, iso);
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

function newestFirst<T extends Job>(jobs: T[]): T[] {
  const byId = [...jobs].sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  return byId.sort((a, b) => {
    const left = a.listed_on || '';
    const right = b.listed_on || '';
    if (left === right) return 0;
    return left < right ? 1 : -1;
  });
}

function spreadOrgs<T extends Job>(jobs: T[]): T[] {
  const pool = [...jobs];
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
  return out;
}

function recommendedGroups<T extends Job>(jobs: T[]): T[] {
  const dated = sortByDeadline(jobs.filter((j) => j.daysLeft !== null));
  const undated = jobs.filter((j) => j.daysLeft === null);
  const vacancies = newestFirst(undated.filter((j) => !j.roster_like));
  const roster = newestFirst(undated.filter((j) => j.roster_like));
  return [...spreadOrgs(dated), ...spreadOrgs(vacancies), ...spreadOrgs(roster)];
}

/**
 * Recommended order: dated jobs soonest deadline first, then undated vacancies newest first,
 * then undated roster-like jobs newest first, then jobs not confirmed for OLD_DAYS last.
 * Never more than two in a row from one organisation while another organisation has jobs left
 * inside each of those groups. "Soonest deadline" stays sortByDeadline.
 */
export function recommendedOrder<T extends Job>(jobs: T[]): T[] {
  const fresh = jobs.filter((j) => j.seenDaysAgo === null || j.seenDaysAgo <= OLD_DAYS);
  const stale = jobs.filter((j) => j.seenDaysAgo !== null && j.seenDaysAgo > OLD_DAYS);
  return [...recommendedGroups(fresh), ...recommendedGroups(stale)];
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
export type DeadlineFilter = 'soon' | 'month' | 'later' | 'rolling' | 'none';

export const DEADLINE_LABELS: Record<DeadlineFilter, string> = {
  soon: `Closing within ${SOON_DAYS} days`,
  month: `Closing in ${SOON_DAYS + 1}–30 days`,
  later: 'Closing in more than 30 days',
  rolling: 'Rolling / open until filled',
  none: 'No deadline listed',
};

export function matchesDeadline(job: Job, filter: DeadlineFilter | null): boolean {
  if (!filter) return true;
  if (filter === 'rolling') return job.daysLeft === null && job.facts?.rolling === true;
  if (filter === 'none') return job.daysLeft === null && job.facts?.rolling !== true;
  if (job.daysLeft === null) return false;
  if (filter === 'soon') return job.daysLeft <= SOON_DAYS;
  if (filter === 'month') return job.daysLeft > SOON_DAYS && job.daysLeft <= 30;
  return job.daysLeft > 30;
}
