/**
 * @jest-environment node
 */
import { buildJobPostingJsonLd, isConfirmedFullyRemote } from '../site/jobPostingJsonLd';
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

  it('omits schema without posted_on', () => {
    expect(buildJobPostingJsonLd(job({ posted_on: null }))).toBeNull();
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

  it('never emits the placeholder country ZZ or a country-less place', () => {
    const inputs = [
      remoteUs(),
      remoteUs({ country_iso: null }),
      job(),
      job({ country_iso: null, location: 'Global - Remote Work', locations: [] }),
    ];
    for (const input of inputs) {
      const json = JSON.stringify(buildJobPostingJsonLd(input));
      expect(json).not.toContain('ZZ');
    }
    const ld = buildJobPostingJsonLd(job()) as { jobLocation: { address: Record<string, unknown> } };
    expect(ld.jobLocation.address.addressCountry).toBe('ET');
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

  it('does not say Remote in the fallback description unless the role is confirmed remote', () => {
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

  it('does not treat remote sensing or remote areas as remote work', () => {
    expect(check({ title: 'Remote Sensing Analyst', location: 'United States' })).toBe(false);
    expect(check({ location: 'Remote locations in Kenya' })).toBe(false);
  });
});
