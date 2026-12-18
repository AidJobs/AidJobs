/**
 * @jest-environment node
 */

import { alertSitemapZeroJobs } from '../site/sitemapAlert';

describe('alertSitemapZeroJobs', () => {
  it('POSTs reason to the backend anomaly endpoint', async () => {
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const fetchImpl: typeof fetch = async (input, init) => {
      calls.push({ url: String(input), init });
      return new Response(
        JSON.stringify({
          status: 'ok',
          data: { delivery: 'log_only', http_status: null, reason: 'ready_zero' },
        }),
        { status: 200, headers: { 'content-type': 'application/json' } },
      );
    };
    const result = await alertSitemapZeroJobs({
      origin: 'http://backend.test',
      reason: 'ready_zero',
      fetchImpl,
    });
    expect(result).toEqual({
      delivery: 'log_only',
      http_status: null,
      reason: 'ready_zero',
    });
    expect(calls).toHaveLength(1);
    expect(calls[0].url).toBe('http://backend.test/api/sitemap/anomaly');
    expect(calls[0].init?.method).toBe('POST');
    expect(calls[0].init?.body).toBe(JSON.stringify({ reason: 'ready_zero' }));
  });

  it('returns null and warns when the backend is down', async () => {
    const warn = jest.spyOn(console, 'warn').mockImplementation(() => {});
    const fetchImpl: typeof fetch = async () => {
      throw new Error('offline');
    };
    const result = await alertSitemapZeroJobs({
      origin: 'http://backend.test',
      fetchImpl,
    });
    expect(result).toBeNull();
    expect(warn).toHaveBeenCalled();
    warn.mockRestore();
  });
});
