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

function jobLocations(job: PublicJob): object[] {
  const places = job.locations.length
    ? job.locations
    : job.location
      ? [job.location]
      : [];
  const nodes: object[] = places.map((name) => ({
    '@type': 'Place',
    address: {
      '@type': 'PostalAddress',
      addressLocality: name,
      ...(job.country_iso ? { addressCountry: job.country_iso } : {}),
    },
  }));
  if (job.is_remote || job.facts.remote) {
    nodes.push({
      '@type': 'Place',
      address: {
        '@type': 'PostalAddress',
        addressCountry: job.country_iso || 'ZZ',
      },
    });
  }
  return nodes;
}

/**
 * JobPosting JSON-LD when required fields exist.
 * datePosted: employer posted_on only in this step (growth 4.4 first-seen rule needs crawl
 * join data; omit schema rather than guess from created_at alone).
 */
export function buildJobPostingJsonLd(job: PublicJob): object | null {
  const description = (job.description?.trim() || factualDescription(job)).trim();
  const datePosted = job.posted_on?.slice(0, 10) || null;
  if (!job.title.trim() || !description || !datePosted || !job.org.trim()) return null;

  const locations = jobLocations(job);
  const remote = job.is_remote === true || job.facts.remote === true;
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
    if (job.country_iso) {
      posting.applicantLocationRequirements = {
        '@type': 'Country',
        name: job.country_iso,
      };
    }
  }
  if (locations.length) posting.jobLocation = locations.length === 1 ? locations[0] : locations;

  return posting;
}
