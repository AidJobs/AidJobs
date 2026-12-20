/**
 * T6-23: browser loadPublicJob stays live / uncached.
 */
import { loadPublicJob } from '@/lib/site/loadPublicJob';

describe('T6-23 loadPublicJob in the browser', () => {
  const originalFetch = global.fetch;

  afterEach(() => {
    global.fetch = originalFetch;
  });

  it('omits next when window is defined', async () => {
    expect(typeof window).toBe('object');
    const fetchSpy = jest.fn(async () => ({
      ok: false,
      status: 404,
      json: async () => ({}),
    })) as unknown as typeof fetch;
    global.fetch = fetchSpy;

    await loadPublicJob('11111111-1111-4111-8111-111111111111', {
      origin: '',
    });

    const init = fetchSpy.mock.calls[0]?.[1] as RequestInit & { next?: unknown };
    expect(init.next).toBeUndefined();
  });
});
