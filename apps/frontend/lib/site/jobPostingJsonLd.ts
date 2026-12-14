import type { PublicJob } from './loadPublicJob';
import { factualDescription } from './loadPublicJob';
import { SITE_URL } from './siteUrl';
import { jobPath } from './jobPath';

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

/**
 * A place string that only names a work arrangement ("Remote", "Remote (in the U.S.)", "Hybrid")
 * is not a place; it must never become an `addressLocality`.
 */
const MODALITY_ONLY_PLACE =
  /^\s*\(?\s*(?:fully\s+|100\s?%\s+)?(?:remote|hybrid|work from home|home[- ]based|anywhere)\s*\)?(?:\s*[-\u2013,(]?\s*(?:in\s+)?(?:the\s+)?(?:u\.?s\.?a?\.?|united states)\s*\)?)?\s*$/i;

/** Physical places only. The country is required by the caller. */
function jobLocations(job: PublicJob, country: string): object[] {
  const places = (
    job.locations.length ? job.locations : job.location ? [job.location] : []
  ).filter((name) => !MODALITY_ONLY_PLACE.test(name));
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
];
/** The title or a place field names remote work. */
const REMOTE_IN_PLACE_OR_TITLE =
  /\bremote\b(?!\s+(?:sensing|areas?|locations?|communit(?:y|ies)|villages?|field|settings?))/i;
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
 * datePosted: employer posted_on only in this step (growth 4.4 first-seen rule needs crawl
 * join data; omit schema rather than guess from created_at alone).
 */
export function buildJobPostingJsonLd(job: PublicJob): object | null {
  // `is_remote` and `facts.remote` are the site's one "remote, hybrid or home-based" bucket and
  // are not a fully-remote test. Only a confirmed 100% remote role is marked TELECOMMUTE, and the
  // short fallback description may only say "Remote" for such a role.
  const remote = isConfirmedFullyRemote(job);
  const description = (
    job.description?.trim() || factualDescription({ ...job, is_remote: remote })
  ).trim();
  const datePosted = job.posted_on?.slice(0, 10) || null;
  if (!job.title.trim() || !description || !datePosted || !job.org.trim()) return null;

  // Google requires a country on every location, and a remote job needs the country its
  // applicants may live in. The country is never guessed here: it comes from the stored
  // `country_iso` (the location reader). Without it the markup is omitted.
  const country = job.country_iso?.trim().toUpperCase() || null;
  if (!country) return null;

  const locations = remote ? [] : jobLocations(job, country);
  if (!remote && locations.length === 0) return null;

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

  if (job.deadline) posting.validThrough = `${job.deadline.slice(0, 10)}T23:59:59`;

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

  return posting;
}
