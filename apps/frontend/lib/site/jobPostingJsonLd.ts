import type { PublicJob } from './loadPublicJob';
import { factualDescription } from './loadPublicJob';
import { resolveJobPostingDates } from './jobPostingDates';
import { safeHttpUrl } from './safeHttpUrl';
import { SITE_URL } from './siteUrl';
import { jobPath } from './jobPath';

/** External apply URL for structured data — http(s) only; unsafe schemes are omitted (T8-10). */
export function safeApplyUrlForJsonLd(applyUrl: unknown): string | null {
  return safeHttpUrl(applyUrl);
}

/** Map AidJobs contract labels to schema.org / Google employmentType when clear. */
const EMPLOYMENT_TYPE: Record<string, string> = {
  'Fixed term': 'FULL_TIME',
  Permanent: 'FULL_TIME',
  Consultancy: 'CONTRACTOR',
  Consultant: 'CONTRACTOR',
  Internship: 'INTERN',
  Fellowship: 'OTHER',
  Temporary: 'TEMPORARY',
  Volunteer: 'VOLUNTEER',
  'Part time': 'PART_TIME',
};

function employmentType(job: PublicJob): string | undefined {
  const fromFacts = job.facts.contract?.trim();
  if (fromFacts && EMPLOYMENT_TYPE[fromFacts]) return EMPLOYMENT_TYPE[fromFacts];
  const raw = job.contract_type?.trim();
  if (!raw) return undefined;
  for (const [label, value] of Object.entries(EMPLOYMENT_TYPE)) {
    if (raw.toLowerCase().includes(label.toLowerCase())) return value;
  }
  return undefined;
}

/** Work-arrangement words that are never part of a place name. */
const MODALITY_WORDS =
  /\b(?:fully\s+|100\s?%\s+)?(?:remote(?:\s+work(?:ing)?)?|hybrid|telework(?:ing)?|work from home|home[- ]based)\b/gi;
/** Left over after the work-arrangement words are removed: not a place. */
const NO_PLACE_LEFT =
  /^(?:global|worldwide|anywhere|virtual|international|home|within|in|from|or|and)$/i;
const US_ONLY = /^(?:the\s+)?(?:u\.?s\.?a?\.?|united states(?: of america)?)$/i;
const MAX_PLACE_LENGTH = 120;
const MARK = '\u0001';

/**
 * The physical place in a location string, or null when there is none. A work-arrangement
 * word ("Remote", "Hybrid") is never part of the place: "Hybrid - Washington, DC" gives
 * "Washington, DC", while "Remote", "Remote / Hybrid", "Remote (in the U.S.)" and
 * "United States (Remote)" give null (the country is already sent as `addressCountry`).
 * Whitespace is collapsed and the length capped before any pattern runs, so a crawled
 * string cannot make the patterns slow.
 */
export function physicalPlace(name: string): string | null {
  const collapsed = name.replace(/\s+/g, ' ').trim();
  if (!collapsed || collapsed.length > MAX_PLACE_LENGTH || !/[\p{L}\p{N}]/u.test(collapsed)) {
    return null;
  }
  const marked = collapsed.replace(MODALITY_WORDS, MARK);
  // A real place name ("The Hague", "In Salah") is left alone unless a work-arrangement
  // word was in it.
  if (marked === collapsed) return NO_PLACE_LEFT.test(collapsed) ? null : collapsed;
  // A preposition is dropped only when it directly follows a removed word
  // ("Remote in Kenya", "Remote (in the U.S.)"). Articles stay: "Remote (The Hague)".
  let stripped = marked
    .replace(/\u0001(?:[\s(]+(?:within|in|from)\b)*/gi, ' ')
    .replace(/\(\s*\)/g, ' ')
    .replace(/^[\s\-\u2013\u2014,:;/)|]+/, '')
    .replace(/[\s\-\u2013\u2014,:;/(|]+$/, '');
  const wrapped = /^\(([^()]*)\)$/.exec(stripped);
  if (wrapped) stripped = wrapped[1];
  if (!stripped.includes(')')) stripped = stripped.replace(/^\(+/, '');
  if (!stripped.includes('(')) stripped = stripped.replace(/\)+$/, '');
  stripped = stripped.replace(/\s{2,}/g, ' ').trim();
  if (!stripped || NO_PLACE_LEFT.test(stripped) || US_ONLY.test(stripped)) return null;
  return stripped;
}

/** Physical places only. The country is required by the caller. */
function jobLocations(job: PublicJob, country: string): object[] {
  const places = (job.locations.length ? job.locations : job.location ? [job.location] : [])
    .map(physicalPlace)
    .filter((name): name is string => name !== null);
  return places.map((name) => ({
    '@type': 'Place',
    address: {
      '@type': 'PostalAddress',
      addressLocality: name,
      addressCountry: country,
    },
  }));
}

/** Words that say the role is NOT (only) remote. Any hit rules out `TELECOMMUTE`. */
const NOT_FULLY_REMOTE_SIGNS: RegExp[] = [
  /\bhybrid\b/i,
  /\bon[- ]?site\b/i,
  /\bin[- ]office\b/i,
  /\b(?:in|at)\s+the\s+office\b/i,
  /\boffice[- ]based\b/i,
  /\bin[- ]person\b/i,
  /\b(?:not|no|non|without)[\s-]+(?:a\s+)?(?:fully[\s-]+)?remote\b/i,
  // "not eligible for fully remote work", "is not a remote position", "not currently remote".
  /\bnot\s+(?:\w+\s+){0,3}(?:fully\s+)?remote\b/i,
  /\b(?:does|do|did)\s+not\s+(?:offer|allow|permit|provide|include|involve)\b[^.\n]{0,60}\bremote\b/i,
  // "Remote work is not permitted / isn't an option", "isn't remote", "cannot work remotely".
  /\bremote\s+(?:work(?:ing)?\s+)?(?:is\s+|are\s+)?(?:not|isn'?t|aren'?t|unavailable)\b/i,
  /\b(?:isn'?t|aren'?t|cannot|can'?t|unable\s+to)\s+(?:\w+\s+){0,3}remote(?:ly)?\b/i,
  // Partial or conditional remote work.
  /\b(?:partial(?:ly)?|partly|occasional(?:ly)?|some|limited|flexible)\s+remote\b/i,
  /\bremote\s+(?:work(?:ing)?\s+)?(?:may|might|is\s+(?:limited|occasional|possible|eligible))\b/i,
  /\bremote[- ]eligible\b/i,
  /\bup\s+to\s+\d+\s?%\s+remote\b/i,
  // A set number of days in a place of work, an office, commuting or relocating.
  /\b(?:one|two|three|four|1|2|3|4)\s+days?\s+(?:a|per|each|every)\s+week\b/i,
  /\b(?:in|at|to|from|visit)\s+(?:our|the)\s+(?:\w+\s+){0,2}offices?\b(?!\s+of\b)/i,
  /\b(?:based\s+(?:at|in)|visits?(?:\s+to)?|travel(?:l?ing)?\s+to|meet\s+at)\s+(?:(?:our|the)\s+)?(?:\w+\s+){0,2}(?:headquarters|hq)\b/i,
  /\b(?:in|at|to)\s+the\s+workplace\b/i,
  /\bwithin\s+\w+\s+(?:miles?|mi|km|kilomet(?:er|re)s)\b/i,
  // "Remote positions are not available", "Fully remote roles are not offered".
  /\bremote\b[^.\n]{0,30}\b(?:is|are)\s+not\b/i,
  // Negotiable or on request is not a promise.
  /\bremote\b[^.\n]{0,40}\b(?:negotiable|(?:up)?on\s+request)\b/i,
  /\b(?:negotiable|(?:up)?on\s+request)\b[^.\n]{0,40}\bremote\b/i,
  /\bcommut(?:e|ing)\b/i,
  /\b(?:must|required\s+to|need\s+to|willing\s+to|able\s+to)\s+relocate\b/i,
];
/** The title or a place field names remote work. */
const REMOTE_IN_PLACE_OR_TITLE =
  /\bremote\b(?!\s+(?:sensing|monitoring|areas?|locations?|communit(?:y|ies)|villages?|districts?|regions?|provinces?|islands?|field|settings?))/i;
/** The text says outright that the role is fully remote. */
const EXPLICIT_FULLY_REMOTE = /\b(?:fully|100\s?%|entirely|completely)[\s-]+remote\b/i;

/**
 * True only when a job is confirmed 100% remote, the only case Google allows for
 * `jobLocationType: TELECOMMUTE` (hybrid, occasional or negotiable remote work must not be marked).
 * All of: the server's work-style label is exactly "Remote" (not Hybrid, Home-based or a join);
 * the title or a place says Remote, or the text says fully/100%/entirely remote; and no hybrid,
 * on-site, in-office, in-person or negated-remote wording anywhere in the title, places or text.
 * Precision over recall: a role that is ambiguous is not marked remote.
 */
export function isConfirmedFullyRemote(
  job: Pick<PublicJob, 'title' | 'location' | 'locations' | 'description' | 'facts'>,
): boolean {
  if (job.facts.modality?.trim().toLowerCase() !== 'remote') return false;
  const placeText = [job.title, job.location, ...job.locations].filter(Boolean).join(' | ');
  const description = job.description ?? '';
  const says = REMOTE_IN_PLACE_OR_TITLE.test(placeText) || EXPLICIT_FULLY_REMOTE.test(description);
  if (!says) return false;
  return !NOT_FULLY_REMOTE_SIGNS.some((sign) => sign.test(placeText) || sign.test(description));
}

/**
 * JobPosting JSON-LD when required fields exist.
 * datePosted / validThrough follow resolveJobPostingDates (T2-20): employer posted_on,
 * or first-seen via date_posted only when first_seen_at is present (fail closed).
 * validThrough is the employer's deadline only; without one it is omitted.
 */
export function buildJobPostingJsonLd(job: PublicJob): object | null {
  // `is_remote` and `facts.remote` are the site's one "remote, hybrid or home-based" bucket and
  // are not a fully-remote test. Only a confirmed 100% remote role is marked TELECOMMUTE, and the
  // short fallback description may only say "Remote" for such a role.
  const remote = isConfirmedFullyRemote(job);
  // Google requires a country on every location, and a remote job needs the country its
  // applicants may live in. The country is never guessed here: it comes from the stored
  // `country_iso` (the location reader) and must be a two-letter code that is not the
  // placeholder "ZZ" or "XX". Without it the markup is omitted.
  const country = job.country_iso?.trim().toUpperCase() || null;
  if (!country || !/^[A-Z]{2}$/.test(country) || country === 'ZZ' || country === 'XX') return null;

  const locations = remote ? [] : jobLocations(job, country);
  if (!remote && locations.length === 0) return null;

  // The short fallback description names the first physical place, never the raw location
  // string (which may say "Remote" or "Hybrid"), and says "Remote" only for a confirmed role.
  const firstPlace = (job.locations.length ? job.locations : [job.location])
    .map((name) => (name ? physicalPlace(name) : null))
    .find((name): name is string => name !== null);
  const description = (
    job.description?.trim() ||
    factualDescription({ ...job, location: firstPlace ?? null, is_remote: remote })
  ).trim();
  const dates = resolveJobPostingDates(job);
  const datePosted = dates.datePosted;
  if (!job.title.trim() || !description || !datePosted || !job.org.trim()) return null;

  const url = `${SITE_URL}${jobPath(job.title, job.id)}`;
  const posting: Record<string, unknown> = {
    '@context': 'https://schema.org/',
    '@type': 'JobPosting',
    title: job.title,
    description,
    datePosted,
    hiringOrganization: {
      '@type': 'Organization',
      name: job.org,
    },
    identifier: {
      '@type': 'PropertyValue',
      name: 'AidJobs',
      value: job.id,
    },
    url,
    directApply: false,
  };

  if (dates.validThroughDate) posting.validThrough = `${dates.validThroughDate}T23:59:59`;

  const emp = employmentType(job);
  if (emp) posting.employmentType = emp;

  if (remote) {
    posting.jobLocationType = 'TELECOMMUTE';
    posting.applicantLocationRequirements = {
      '@type': 'Country',
      name: country,
    };
  }
  if (locations.length) posting.jobLocation = locations.length === 1 ? locations[0] : locations;

  // Posting `url` is the AidJobs job page only. Employer apply_url is never emitted —
  // including when unsafe (javascript:/data:/mailto:); see safeApplyUrlForJsonLd (T8-10).
  return posting;
}
