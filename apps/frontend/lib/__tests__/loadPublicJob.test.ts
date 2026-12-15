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
