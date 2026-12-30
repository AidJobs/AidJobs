/**
 * @jest-environment node
 */
import { buildJobPostingJsonLd, isConfirmedFullyRemote, physicalPlace } from '../site/jobPostingJsonLd';
import { resolveJobPostingDates } from '../site/jobPostingDates';
import { EMPTY_FACTS } from '../site/facts';
import type { PublicJob } from '../site/loadPublicJob';

function job(over: Partial<PublicJob> = {}): PublicJob {
  return {
    id: '59622800-1234-5678-9abc-def012345678',
    title: 'Child Protection Officer',
    org: 'UNICEF',
    location: 'Addis Ababa, Ethiopia',
    country_iso: 'ET',
    is_remote: false,
    locations: ['Addis Ababa, Ethiopia'],
    deadline: '2026-12-31',
    apply_url: 'https://example.org/apply',
    last_seen_at: null,
    posted_on: '2026-11-01',
    created_at: '2026-11-02T00:00:00+00:00',
    first_seen_at: null,
    working_end_at: null,
    date_posted: '2026-11-01',
    valid_through: '2026-12-31',
    description: 'Lead child protection programmes.',
    contract_type: null,
    work_modality: null,
    salary_range_text: null,
    facts: { ...EMPTY_FACTS, contract: 'Fixed term' },
    ...over,
  };
}

/** A confirmed fully remote US role: Remote label, a Remote place, no hybrid or office wording. */
function remoteUs(over: Partial<PublicJob> = {}): PublicJob {
  return job({
    title: 'Staff Software Engineer',
    org: 'Mozilla Foundation',
    location: 'Remote US',
    locations: ['Remote US'],
    country_iso: 'US',
    is_remote: true,
    description: 'Build the browser. Hiring ranges: US Tier 1 $163,000-$217,000.',
    facts: { ...EMPTY_FACTS, remote: true, modality: 'Remote' },
    ...over,
  });
}

describe('buildJobPostingJsonLd', () => {
  it('emits JobPosting when required fields exist', () => {
    const ld = buildJobPostingJsonLd(job()) as Record<string, unknown>;
    expect(ld['@type']).toBe('JobPosting');
    expect(ld.title).toBe('Child Protection Officer');
    expect(ld.datePosted).toBe('2026-11-01');
    expect(ld.employmentType).toBe('FULL_TIME');
    expect(ld.validThrough).toContain('2026-12-31');
  });

  it('omits schema without posted_on when D7 is not ready', () => {
    expect(
      buildJobPostingJsonLd(
        job({
          posted_on: null,
          first_seen_at: null,
          date_posted: '2026-11-02',
          created_at: '2026-11-02T00:00:00+00:00',
        }),
      ),
    ).toBeNull();
  });

  it('emits datePosted from date_posted when posted_on is missing and D7 is ready', () => {
    const ld = buildJobPostingJsonLd(
      job({
        posted_on: null,
        first_seen_at: '2026-11-02T00:00:00+00:00',
        date_posted: '2026-11-02',
        deadline: null,
        valid_through: '2027-01-01',
        working_end_at: '2027-01-01',
      }),
    ) as Record<string, unknown>;
    expect(ld.datePosted).toBe('2026-11-02');
    expect(ld).not.toHaveProperty('validThrough');
  });

  it('sends no validThrough for a job without an employer deadline', () => {
    const undated = {
      first_seen_at: '2026-11-02T00:00:00+00:00',
      deadline: null,
      valid_through: '2027-01-01',
      working_end_at: '2027-01-01',
    };
    const rolling = { ...EMPTY_FACTS, rolling: true };
    for (const j of [
      job(undated),
      job({ ...undated, facts: rolling }),
      job({ ...undated, working_end_at: null }),
      job({ ...undated, valid_through: null }),
      remoteUs(undated),
    ]) {
      const ld = buildJobPostingJsonLd(j) as Record<string, unknown>;
      expect(ld['@type']).toBe('JobPosting');
      expect(ld.datePosted).toBe('2026-11-01');
      expect(ld).not.toHaveProperty('validThrough');
    }
  });

  it('sends the employer deadline as validThrough when D7 is ready', () => {
    const ld = buildJobPostingJsonLd(
      job({
        posted_on: null,
        first_seen_at: '2026-11-02T00:00:00+00:00',
        date_posted: '2026-11-02',
        deadline: '2026-12-15',
        valid_through: '2027-01-01',
        working_end_at: '2027-01-01',
      }),
    ) as Record<string, unknown>;
    expect(ld.datePosted).toBe('2026-11-02');
    expect(ld.validThrough).toBe('2026-12-15T23:59:59');
  });

  it('keeps visible/JsonLd datePosted ISO parity for employer posted_on', () => {
    const j = job({ posted_on: '2026-11-01', date_posted: '2026-11-01' });
    const ld = buildJobPostingJsonLd(j) as Record<string, unknown>;
    expect(resolveJobPostingDates(j).datePosted).toBe(ld.datePosted);
    expect(resolveJobPostingDates(j).visiblePosting?.iso).toBe(ld.datePosted);
  });

  it('marks a confirmed fully remote role TELECOMMUTE with the applicant country and no place', () => {
    const ld = buildJobPostingJsonLd(remoteUs()) as Record<string, unknown>;
    expect(ld).not.toBeNull();
    expect(ld.jobLocationType).toBe('TELECOMMUTE');
    expect(ld.applicantLocationRequirements).toEqual({ '@type': 'Country', name: 'US' });
    expect(ld.jobLocation).toBeUndefined();
  });

  it('omits the schema when the country is missing, remote or not', () => {
    expect(buildJobPostingJsonLd(remoteUs({ country_iso: null }))).toBeNull();
    expect(buildJobPostingJsonLd(job({ country_iso: null }))).toBeNull();
    expect(buildJobPostingJsonLd(job({ country_iso: '  ' }))).toBeNull();
  });

  it('never emits the placeholder country ZZ or XX, or anything that is not a two-letter code', () => {
    for (const country_iso of ['ZZ', 'zz', 'XX', 'USA', 'U', '1', 'U S']) {
      expect(buildJobPostingJsonLd(remoteUs({ country_iso }))).toBeNull();
      expect(buildJobPostingJsonLd(job({ country_iso }))).toBeNull();
    }
  });

  it('upper-cases a stored country and keeps the dates and type on the remote path', () => {
    const ld = buildJobPostingJsonLd(
      remoteUs({ country_iso: ' us ', posted_on: '2026-12-01', deadline: '2026-12-31', contract_type: 'Permanent' }),
    ) as Record<string, unknown>;
    expect(ld.applicantLocationRequirements).toEqual({ '@type': 'Country', name: 'US' });
    expect(ld.datePosted).toBe('2026-12-01');
    expect(ld.validThrough).toBe('2026-12-31T23:59:59');
    expect(ld.jobLocationType).toBe('TELECOMMUTE');
    const located = buildJobPostingJsonLd(job({ country_iso: 'et' })) as {
      jobLocation: { address: Record<string, unknown> };
    };
    expect(located.jobLocation.address.addressCountry).toBe('ET');
  });

  it('is_remote and facts.remote alone do not mark TELECOMMUTE (hybrid, home-based, benefits)', () => {
    const ld = buildJobPostingJsonLd(
      job({
        title: 'Resettlement Coordinator',
        location: 'Durham, NC',
        locations: ['Durham, NC'],
        country_iso: 'US',
        is_remote: true,
        description: 'This is a Hybrid role, up to 30% remote, with the flexibility to be 100% in office.',
        facts: { ...EMPTY_FACTS, remote: true, modality: 'Remote / Hybrid' },
      }),
    ) as Record<string, unknown>;
    expect(ld.jobLocationType).toBeUndefined();
    expect(ld.applicantLocationRequirements).toBeUndefined();
    expect((ld.jobLocation as { address: Record<string, unknown> }).address.addressLocality).toBe(
      'Durham, NC',
    );
  });

  it('keeps a hybrid job as a located job without TELECOMMUTE', () => {
    const ld = buildJobPostingJsonLd(
      job({
        title: 'Principal, Programs and Policy',
        location: 'Washington, DC',
        locations: ['Washington, DC'],
        country_iso: 'US',
        is_remote: true,
        description: 'This is a hybrid role, with employees working in the office on Tuesdays and Wednesdays.',
        facts: { ...EMPTY_FACTS, remote: true, modality: 'Hybrid' },
      }),
    ) as Record<string, unknown>;
    expect(ld.jobLocationType).toBeUndefined();
    expect(ld.jobLocation).toBeDefined();
  });

  it('never uses a modality-only string as a place', () => {
    const ld = buildJobPostingJsonLd(
      job({
        location: 'Remote (in the U.S.)',
        locations: ['Remote (in the U.S.)', 'Remote'],
        country_iso: 'US',
        is_remote: true,
        description: 'A role at the office.',
        facts: { ...EMPTY_FACTS, remote: true, modality: 'Remote / Hybrid' },
      }),
    );
    expect(ld).toBeNull();
  });

  it('keeps only the physical place when a location mixes a work arrangement with a place', () => {
    const ld = buildJobPostingJsonLd(
      job({
        country_iso: 'US',
        location: 'Remote',
        locations: ['Remote', 'Hybrid - Washington, DC', 'Remote - Kenya', 'Nairobi, Kenya'],
        description: 'On site role.',
        facts: { ...EMPTY_FACTS, modality: 'Hybrid' },
      }),
    ) as { jobLocation: { address: { addressLocality: string } }[] };
    expect(ld.jobLocation.map((l) => l.address.addressLocality)).toEqual([
      'Washington, DC',
      'Kenya',
      'Nairobi, Kenya',
    ]);
  });

  it('does not say Remote in the fallback description unless the role is confirmed remote', () => {
    const mixed = buildJobPostingJsonLd(
      job({
        description: null,
        country_iso: 'US',
        location: 'Remote (US)',
        locations: ['Remote (US)', 'Chicago, IL'],
        is_remote: true,
        facts: { ...EMPTY_FACTS, remote: true, modality: 'Hybrid' },
      }),
    ) as Record<string, unknown>;
    expect(String(mixed.description)).toContain('(Chicago, IL)');
    expect(String(mixed.description)).not.toContain('Remote');

    const hybrid = buildJobPostingJsonLd(
      job({
        description: null,
        country_iso: 'US',
        location: 'Chicago, IL',
        locations: ['Chicago, IL'],
        is_remote: true,
        facts: { ...EMPTY_FACTS, remote: true, modality: 'Hybrid' },
      }),
    ) as Record<string, unknown>;
    expect(String(hybrid.description)).toContain('Chicago, IL');
    expect(String(hybrid.description)).not.toContain('(Remote)');
  });
});

describe('isConfirmedFullyRemote', () => {
  const base = {
    title: 'Program Manager',
    location: 'United States',
    locations: [] as string[],
    description: null as string | null,
    facts: { ...EMPTY_FACTS, remote: true, modality: 'Remote' },
  };
  const check = (over: Record<string, unknown>) => isConfirmedFullyRemote({ ...base, ...over } as never);

  it('accepts a Remote place with the Remote label', () => {
    expect(check({ location: 'Remote US', locations: ['Remote US'] })).toBe(true);
    expect(check({ location: 'Remote - New Jersey', locations: ['Remote - New Jersey'] })).toBe(true);
    expect(check({ location: 'Remote - US' })).toBe(true);
  });

  it('accepts explicit fully remote wording in the text', () => {
    expect(
      check({
        description: 'This role location is flexible anywhere in North America for fully remote candidates.',
      }),
    ).toBe(true);
    expect(check({ description: 'This is a 100% remote position.' })).toBe(true);
  });

  it('rejects when the label is not exactly Remote', () => {
    for (const modality of ['Hybrid', 'Remote / Hybrid', 'Home-based', 'Home-based / Remote', null]) {
      expect(check({ location: 'Remote US', facts: { ...EMPTY_FACTS, modality } })).toBe(false);
    }
  });

  it('rejects when only the description mentions remote in passing (no Remote place, no fully remote)', () => {
    expect(
      check({
        description: 'Benefits: a generous allowance for health, wellness, childcare and remote-work costs.',
      }),
    ).toBe(false);
    expect(
      check({
        description: 'We offer flexibility to work remotely, with regular in-office presence eight times a month.',
      }),
    ).toBe(false);
  });

  it('rejects hybrid, on-site, in-office, in-person and negated wording even next to a Remote place', () => {
    const texts = [
      'PATH does not offer fully remote positions. While some roles may include a hybrid schedule.',
      'Please note that this is fully in person, and does not involve remote or hybrid work.',
      'This is a Hybrid role- up to 30% remote, with the flexibility to be 100% in office when needed.',
      'This position is not remote.',
      'This is a non-remote role based at our onsite location.',
      'We expect our internships will proceed in-person (or in a hybrid model).',
      'Please note: This role is not eligible for fully remote work, and requires 3-4 days minimum in the office.',
    ];
    for (const description of texts) {
      expect(check({ location: 'Remote US', description })).toBe(false);
    }
    expect(check({ location: 'Hybrid within Washington D.C. Metro area' })).toBe(false);
  });

  it('rejects negated, partial, conditional and office or relocation wording', () => {
    const texts = [
      'Remote work is not permitted for this position.',
      'Remote work is not available.',
      "Remote work isn't an option for this role.",
      'Remote working is not possible.',
      "This role isn't remote.",
      'You cannot work remotely in this role.',
      'This is a partially remote role.',
      'Partly remote, with travel.',
      'The team offers some remote days.',
      'Remote work may be permitted up to two days a week.',
      'This role is remote eligible after probation.',
      'Staff are expected in our DC office three days a week.',
      'Work from the office two days per week.',
      'You must reside within commuting distance of Chicago.',
      'Candidates must relocate to Geneva.',
      'This is up to 100% remote.',
      'Remote positions are not available.',
      'Fully remote positions are not offered.',
      'Remote is negotiable after six months.',
      'Remote work is available on request.',
      'Quarterly visits to our Nairobi headquarters are required.',
      'You must live within 50 miles of Denver.',
      'Mondays and Fridays in the workplace.',
      'Quarterly visits to headquarters.',
      'Travel to HQ is expected each quarter.',
      'Meet at headquarters quarterly.',
      'You must live within fifty miles of the site.',
      'Visit our office monthly.',
      'Report to the workplace weekly.',
    ];
    for (const description of texts) {
      expect(check({ location: 'Remote US', description })).toBe(false);
    }
  });

  it('does not reject a clean fully remote posting that mentions an Office of the ...', () => {
    expect(
      check({
        location: 'Remote US',
        description: 'This is a fully remote role reporting to the Office of the Executive Director.',
      }),
    ).toBe(true);
  });

  it('does not accept a remote monitoring or remote districts title as remote work', () => {
    expect(check({ title: 'Remote Monitoring Officer', location: 'Juba, South Sudan' })).toBe(false);
    expect(check({ title: 'Health Officer, Remote Districts', location: 'Kenya' })).toBe(false);
  });

  it('does not treat remote sensing or remote areas as remote work', () => {
    expect(check({ title: 'Remote Sensing Analyst', location: 'United States' })).toBe(false);
    expect(check({ location: 'Remote locations in Kenya' })).toBe(false);
  });
});
describe('physicalPlace', () => {
  it('strips work-arrangement words and keeps the place', () => {
    expect(physicalPlace('Hybrid - Washington, DC')).toBe('Washington, DC');
    expect(physicalPlace('Remote - Kenya')).toBe('Kenya');
    expect(physicalPlace('Remote (Kenya)')).toBe('Kenya');
    expect(physicalPlace('Nairobi (Hybrid)')).toBe('Nairobi');
    expect(physicalPlace('Remote, Canada')).toBe('Canada');
    expect(physicalPlace('  Addis   Ababa,  Ethiopia ')).toBe('Addis Ababa, Ethiopia');
    expect(physicalPlace('United States')).toBe('United States');
  });
  it('leaves real place names alone', () => {
    for (const name of [
      'The Hague', 'The Gambia', 'In Salah', 'Port of Spain', 'Washington, DC', 'Kuala Lumpur',
      'Global City', 'Virtual Office Park', "Cote d'Ivoire", 'San Jose, Costa Rica', 'New York, New York, United States',
    ]) {
      expect(physicalPlace(name)).toBe(name);
    }
    expect(physicalPlace('The Hague, Netherlands (Remote)')).toBe('The Hague, Netherlands');
    expect(physicalPlace('Remote (The Hague)')).toBe('The Hague');
    expect(physicalPlace('Hybrid (The Gambia)')).toBe('The Gambia');
    expect(physicalPlace('Remote in The Hague')).toBe('The Hague');
    expect(physicalPlace('Remote - The Gambia')).toBe('The Gambia');
    expect(physicalPlace('Remote in Kenya')).toBe('Kenya');
  });
  it('returns null when no place is left', () => {
    for (const name of [
      'Remote', 'Remote / Hybrid', 'Hybrid/Remote', 'Remote Work', 'Telework', 'Virtual', 'Global - Remote Work',
      'Remote (in the U.S.)', 'Remote: US', 'Remote within the US', 'Remote, United States of America',
      'United States (Remote)', 'US-Remote', '', '   ', '()', 'Remote from home', 'Remote work from home',
    ]) {
      expect(physicalPlace(name)).toBeNull();
    }
  });
  it('stays fast on long or whitespace-heavy input', () => {
    const started = Date.now();
    physicalPlace(`Remote${' '.repeat(50_000)}x`);
    physicalPlace(`Remote${' -'.repeat(50_000)}x`);
    expect(Date.now() - started).toBeLessThan(3000);
    expect(physicalPlace('x'.repeat(500))).toBeNull();
  });
});
