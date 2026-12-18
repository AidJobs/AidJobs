/**
 * @jest-environment node
 */
import { safeHttpUrl } from '../site/safeHttpUrl';
import { buildJobPostingJsonLd, safeApplyUrlForJsonLd } from '../site/jobPostingJsonLd';
import { EMPTY_FACTS } from '../site/facts';
import type { PublicJob } from '../site/loadPublicJob';

describe('safeHttpUrl', () => {
  it('accepts absolute http(s) URLs', () => {
    expect(safeHttpUrl('https://example.org/apply')).toBe('https://example.org/apply');
    expect(safeHttpUrl('http://example.org/apply')).toBe('http://example.org/apply');
    expect(safeHttpUrl('  https://example.org/a  ')).toBe('https://example.org/a');
  });

  it('rejects missing, blank, and non-strings', () => {
    expect(safeHttpUrl(null)).toBeNull();
    expect(safeHttpUrl(undefined)).toBeNull();
    expect(safeHttpUrl('')).toBeNull();
    expect(safeHttpUrl('   ')).toBeNull();
    expect(safeHttpUrl(1)).toBeNull();
  });

  it('rejects non-http(s) and hostless values', () => {
    for (const raw of [
      'javascript:alert(1)',
      'data:text/html,hi',
      'mailto:jobs@example.org',
      'ftp://files.example.org/a',
      'file:///etc/passwd',
      '//evil.example/x',
      '/relative/path',
      'not a url',
    ]) {
      expect(safeHttpUrl(raw)).toBeNull();
    }
  });
});

describe('JSON-LD apply URL omit (T8-10)', () => {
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

  it('safeApplyUrlForJsonLd mirrors safeHttpUrl', () => {
    expect(safeApplyUrlForJsonLd('https://example.org/a')).toBe('https://example.org/a');
    expect(safeApplyUrlForJsonLd('javascript:alert(1)')).toBeNull();
  });

  it('never embeds an unsafe apply_url in JobPosting markup', () => {
    const bad = 'javascript:alert(1)';
    const ld = buildJobPostingJsonLd(job({ apply_url: bad }));
    expect(ld).not.toBeNull();
    expect(JSON.stringify(ld)).not.toContain(bad);
    expect(JSON.stringify(ld)).not.toContain('javascript:');
  });
});
