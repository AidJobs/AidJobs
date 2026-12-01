/**
 * @jest-environment node
 */
import { buildJobPostingJsonLd } from '../site/jobPostingJsonLd';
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

  it('allows remote without a place name', () => {
    const ld = buildJobPostingJsonLd(
      job({
        location: null,
        locations: [],
        country_iso: null,
        is_remote: true,
        facts: { ...EMPTY_FACTS, remote: true },
      }),
    );
    expect(ld).not.toBeNull();
    expect((ld as Record<string, unknown>).jobLocationType).toBe('TELECOMMUTE');
  });
});
