/**
 * @jest-environment node
 *
 * T6-01: a backend 503 must become `error` (page throws / keeps last good), never `missing`
 * (which would cache a false 404 under ISR).
 */
import { loadPublicJob } from '@/lib/site/loadPublicJob';

function fakeFetch(status: number, body?: unknown): typeof fetch {
  return (async () =>
    ({
      ok: status >= 200 && status < 300,
      status,
      json: async () => body,
    }) as Response) as typeof fetch;
}

describe('loadPublicJob status mapping (T6-01)', () => {
  it('maps 404 to missing', async () => {
    const result = await loadPublicJob('id', {
      origin: 'http://example.test',
      fetchImpl: fakeFetch(404),
    });
    expect(result).toEqual({ kind: 'missing' });
  });

  it('maps 410 to gone', async () => {
    const result = await loadPublicJob('id', {
      origin: 'http://example.test',
      fetchImpl: fakeFetch(410),
    });
    expect(result).toEqual({ kind: 'gone' });
  });

  it('maps 503 to error, never missing', async () => {
    const result = await loadPublicJob('id', {
      origin: 'http://example.test',
      fetchImpl: fakeFetch(503),
    });
    expect(result.kind).toBe('error');
    if (result.kind === 'error') {
      expect(result.message).toMatch(/503/);
    }
  });
});


describe('loadPublicJob T2-20 date fields', () => {
  it('maps first_seen_at, working_end_at, date_posted and valid_through', async () => {
    const result = await loadPublicJob('id', {
      origin: 'http://example.test',
      fetchImpl: fakeFetch(200, {
        status: 'ok',
        lifecycle: 'open',
        data: {
          id: '11111111-1111-4111-8111-111111111111',
          title: 'Officer',
          org_name: 'Example Org',
          apply_url: 'https://example.org/apply',
          location_raw: 'Nairobi',
          country_iso: 'KE',
          is_remote: false,
          locations: ['Nairobi'],
          deadline: null,
          last_seen_at: '2026-11-10T00:00:00+00:00',
          posted_on: null,
          created_at: '2026-11-02T00:00:00+00:00',
          first_seen_at: '2026-11-02T00:00:00+00:00',
          working_end_at: '2027-01-01',
          date_posted: '2026-11-02',
          valid_through: '2027-01-01',
          description: 'A role.',
          contract_type: null,
          work_modality: null,
          salary_range_text: null,
          facts: {},
        },
      }),
    });
    expect(result.kind).toBe('ok');
    if (result.kind !== 'ok') return;
    expect(result.job.first_seen_at).toBe('2026-11-02T00:00:00+00:00');
    expect(result.job.working_end_at).toBe('2027-01-01');
    expect(result.job.date_posted).toBe('2026-11-02');
    expect(result.job.valid_through).toBe('2027-01-01');
    expect(result.job.posted_on).toBeNull();
  });

  it('leaves D7 date fields null when the API omits them', async () => {
    const result = await loadPublicJob('id', {
      origin: 'http://example.test',
      fetchImpl: fakeFetch(200, {
        status: 'ok',
        lifecycle: 'open',
        data: {
          id: '11111111-1111-4111-8111-111111111111',
          title: 'Officer',
          org_name: 'Example Org',
          apply_url: 'https://example.org/apply',
          locations: ['Nairobi'],
          country_iso: 'KE',
          deadline: '2026-12-31',
          posted_on: '2026-11-01',
          created_at: '2026-11-02T00:00:00+00:00',
          description: 'A role.',
          facts: {},
        },
      }),
    });
    expect(result.kind).toBe('ok');
    if (result.kind !== 'ok') return;
    expect(result.job.first_seen_at).toBeNull();
    expect(result.job.working_end_at).toBeNull();
    expect(result.job.date_posted).toBeNull();
    expect(result.job.valid_through).toBeNull();
    expect(result.job.posted_on).toBe('2026-11-01');
  });
});
