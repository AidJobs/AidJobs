/**
 * @jest-environment node
 */

import {
  jobSitemapFileCount,
  loadSitemapJobCount,
  loadSitemapJobsRange,
  SITEMAP_JOBS_PER_FILE,
  sitemapIdList,
} from '../site/loadSitemapJobs';

function page(
  items: Array<{ id: string; title: string; last_seen_at: string | null }>,
  total: number,
  offset: number,
  next_offset: number | null,
) {
  return {
    status: 'ok',
    data: {
      items,
      total,
      offset,
      limit: items.length || 2,
      next_offset,
      source: 'index',
    },
  };
}

const loadChild = (options: Parameters<typeof loadSitemapJobsRange>[1]) => loadSitemapJobsRange(1, options);

describe('loadSitemapJobsRange', () => {
  it('pages through the range in id order', async () => {
    const fetches: string[] = [];
    const fetchImpl: typeof fetch = async (input) => {
      const url = String(input);
      fetches.push(url);
      if (url.includes('offset=0')) {
        return new Response(
          JSON.stringify(
            page(
              [
                { id: 'a', title: 'A', last_seen_at: '2026-12-01T00:00:00+00:00' },
                { id: 'b', title: 'B', last_seen_at: null },
              ],
              3,
              0,
              2,
            ),
          ),
          { status: 200, headers: { 'content-type': 'application/json' } },
        );
      }
      return new Response(
        JSON.stringify(page([{ id: 'c', title: 'C', last_seen_at: null }], 3, 2, null)),
        { status: 200, headers: { 'content-type': 'application/json' } },
      );
    };
    const jobs = await loadChild({
      origin: 'http://backend.test',
      fetchImpl,
      pageSize: 2,
      sleepImpl: async () => {},
    });
    expect(jobs.map((j) => j.id)).toEqual(['a', 'b', 'c']);
    expect(fetches).toHaveLength(2);
  });

  it('rejects a feed that is out of id order', async () => {
    const fetchImpl: typeof fetch = async () =>
      new Response(
        JSON.stringify(
          page(
            [
              { id: 'b', title: 'B', last_seen_at: null },
              { id: 'a', title: 'A', last_seen_at: null },
            ],
            2,
            0,
            null,
          ),
        ),
        { status: 200, headers: { 'content-type': 'application/json' } },
      );
    await expect(
      loadChild({ origin: 'http://backend.test', fetchImpl, sleepImpl: async () => {} }),
    ).rejects.toThrow(/out of id order/);
  });

  it('throws when pages do not reach total', async () => {
    const fetchImpl: typeof fetch = async () =>
      new Response(
        JSON.stringify(
          page([{ id: 'a', title: 'A', last_seen_at: null }], 2, 0, null),
        ),
        { status: 200, headers: { 'content-type': 'application/json' } },
      );
    await expect(
      loadChild({ origin: 'http://backend.test', fetchImpl, sleepImpl: async () => {} }),
    ).rejects.toThrow(/incomplete/);
  });

  it('throws on ready zero', async () => {
    const fetchImpl: typeof fetch = async () =>
      new Response(JSON.stringify(page([], 0, 0, null)), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      });
    await expect(
      loadChild({ origin: 'http://backend.test', fetchImpl, sleepImpl: async () => {} }),
    ).rejects.toThrow(/ready with zero/);
  });

  it('throws on warming after retries', async () => {
    let n = 0;
    const fetchImpl: typeof fetch = async () => {
      n += 1;
      return new Response(
        JSON.stringify({
          status: 'ok',
          data: { items: [], total: 0, offset: 0, limit: 10, next_offset: null, source: 'warming' },
        }),
        { status: 200, headers: { 'content-type': 'application/json' } },
      );
    };
    await expect(
      loadChild({
        origin: 'http://backend.test',
        fetchImpl,
        maxRetries: 1,
        sleepImpl: async () => {},
      }),
    ).rejects.toThrow(/warming/);
    expect(n).toBeGreaterThan(1);
  });

  it('does not retry 429 (T6-04)', async () => {
    let n = 0;
    const fetchImpl: typeof fetch = async () => {
      n += 1;
      return new Response('slow down', { status: 429 });
    };
    await expect(
      loadChild({
        origin: 'http://backend.test',
        fetchImpl,
        maxRetries: 3,
        sleepImpl: async () => {},
      }),
    ).rejects.toThrow(/429/);
    expect(n).toBe(1);
  });

  it('retries 503 then succeeds', async () => {
    let n = 0;
    const fetchImpl: typeof fetch = async () => {
      n += 1;
      if (n === 1) return new Response('unavailable', { status: 503 });
      return new Response(
        JSON.stringify(page([{ id: 'a', title: 'A', last_seen_at: null }], 1, 0, null)),
        { status: 200, headers: { 'content-type': 'application/json' } },
      );
    };
    const jobs = await loadChild({
      origin: 'http://backend.test',
      fetchImpl,
      maxRetries: 2,
      sleepImpl: async () => {},
    });
    expect(jobs).toHaveLength(1);
    expect(n).toBe(2);
  });
});

describe('sitemap chunking helpers', () => {
  it('counts job sitemap files at 10k and builds id list with static 0', () => {
    expect(SITEMAP_JOBS_PER_FILE).toBe(10_000);
    expect(jobSitemapFileCount(0)).toBe(0);
    expect(jobSitemapFileCount(1)).toBe(1);
    expect(jobSitemapFileCount(10_000)).toBe(1);
    expect(jobSitemapFileCount(10_001)).toBe(2);
    expect(jobSitemapFileCount(25_000)).toBe(3);
    expect(sitemapIdList(25_000)).toEqual([{ id: 0 }, { id: 1 }, { id: 2 }, { id: 3 }]);
  });

  it('loads child 1 only up to the jobs available and refuses id 0', async () => {
    const jobs = Array.from({ length: 5 }, (_, i) => ({
      id: `id-${i}`,
      title: `T${i}`,
      last_seen_at: null,
    }));
    const fetchImpl: typeof fetch = async () =>
      new Response(JSON.stringify(page(jobs, jobs.length, 0, null)), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      });
    const options = { origin: 'http://backend.test', fetchImpl, sleepImpl: async () => {} };
    await expect(loadSitemapJobsRange(0, options)).rejects.toThrow(/invalid sitemap id/);
    expect(await loadSitemapJobCount(options)).toBe(5);
    expect((await loadSitemapJobsRange(1, options)).map((j) => j.id)).toEqual(jobs.map((j) => j.id));
  });
});
