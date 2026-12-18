/**
 * @jest-environment node
 */
import fs from 'fs';
import path from 'path';
import {
  loadOpenJobs,
  OPEN_JOBS_DEV_PARALLEL_CONCURRENCY,
  OPEN_JOBS_MAX_RETRIES,
  OPEN_JOBS_PARALLEL_CONCURRENCY,
  PAGE_SIZE,
  retryDelayMs,
} from '../site/loadJobs';

type Item = Record<string, unknown>;

function item(n: number, extra: Item = {}): Item {
  return {
    id: `job-${n}`,
    title: `Officer ${n}`,
    org_name: 'UNICEF',
    location_raw: 'Nairobi, Kenya',
    country_iso: 'KE',
    deadline: '2026-11-01',
    apply_url: `https://jobs.example.org/${n}`,
    last_seen_at: '2026-10-22T10:00:00+00:00',
    quality_score: 0.9,
    ...extra,
  };
}

function range(from: number, to: number): Item[] {
  return Array.from({ length: to - from }, (_, i) => item(from + i));
}

function body(items: Item[], total: number, source = 'db') {
  return { status: 'ok', data: { items, total, page: 1, size: PAGE_SIZE, source }, error: null };
}

function pageFromUrl(url: string): number {
  const m = url.match(/[?&]page=(\d+)/);
  return m ? Number(m[1]) : 1;
}

/** A fetch that answers each page from `pages` (index = page − 1) and records the URLs asked for. */
function fakeFetch(pages: Array<unknown | Error | number>) {
  const urls: string[] = [];
  let inFlight = 0;
  let maxInFlight = 0;
  const impl = (async (url: string) => {
    urls.push(url);
    const page = pageFromUrl(url);
    inFlight += 1;
    maxInFlight = Math.max(maxInFlight, inFlight);
    try {
      const next = pages[page - 1];
      if (next instanceof Error) throw next;
      if (typeof next === 'number') return new Response('fail', { status: next });
      return new Response(JSON.stringify(next), { status: 200, headers: { 'content-type': 'application/json' } });
    } finally {
      inFlight -= 1;
    }
  }) as unknown as typeof fetch;
  return { impl, urls, maxInFlight: () => maxInFlight };
}

describe('loadOpenJobs', () => {
  it('joins every page and keeps only the fields the site uses', async () => {
    const { impl, urls } = fakeFetch([body(range(0, 100), 185), body(range(100, 185), 185)]);
    const jobs = await loadOpenJobs({ origin: 'https://backend.example', timeoutMs: 5000, fetchImpl: impl });
    expect(jobs).toHaveLength(185);
    expect(urls.sort()).toEqual([
      'https://backend.example/api/search/query?size=100&page=1&view=card',
      'https://backend.example/api/search/query?size=100&page=2&view=card',
    ].sort());
    expect(jobs[0]).toEqual({
      id: 'job-0',
      title: 'Officer 0',
      org: 'UNICEF',
      location: 'Nairobi, Kenya',
      country_iso: 'KE',
      is_remote: false,
      deadline: '2026-11-01',
      apply_url: 'https://jobs.example.org/0',
      last_seen_at: '2026-10-22T10:00:00+00:00',
      // UX-32: org_type / ein_verified kept for hub membership in the composer.
      org_type: null,
      ein_verified: false,
      facts: {
        contract: null,
        grade: null,
        duration: null,
        openTo: null,
        remote: false,
        modality: null,
        language: 'English',
        sectors: [],
        sdgs: [],
        level: null,
        functions: [],
        rolling: false,
        roles: [],
        sector_primary: [],
        sdg_primary: [],
        sector_provenance: null,
      },
    });
  });

  it('whitelists org_type and ein_verified from search items for hub counts', async () => {
    const { impl } = fakeFetch([
      body(
        [
          item(0, { org_type: 'un', ein_verified: true }),
          item(1, { org_type: 12, ein_verified: 'yes' }),
        ],
        2,
      ),
    ]);
    const jobs = await loadOpenJobs({ origin: '', timeoutMs: 5000, fetchImpl: impl });
    expect(jobs[0].org_type).toBe('un');
    expect(jobs[0].ein_verified).toBe(true);
    expect(jobs[1].org_type).toBeNull();
    expect(jobs[1].ein_verified).toBe(false);
  });

  it('whitelists boolean is_remote from search items', async () => {
    const { impl } = fakeFetch([body([item(0, { is_remote: true }), item(1, { is_remote: 'yes' })], 2)]);
    const jobs = await loadOpenJobs({ origin: '', timeoutMs: 5000, fetchImpl: impl });
    expect(jobs[0].is_remote).toBe(true);
    expect(jobs[1].is_remote).toBe(false);
  });

  it('keeps server facts and strips other enrichment fields', async () => {
    const { impl } = fakeFetch([
      body(
        [
          item(0, {
            facts: {
              contract: 'Fixed term',
              grade: 'P-3',
              duration: null,
              openTo: 'International',
              remote: false,
              language: 'English',
              sectors: ['Education'],
              sdgs: [{ goal: 4, name: 'Quality education', colour: '#C5192D' }],
              level: 'Mid-career',
              functions: [],
            },
            functional_role: ['should-not-pass'],
            quality_score: 0.9,
          }),
        ],
        1,
      ),
    ]);
    const jobs = await loadOpenJobs({ origin: '', timeoutMs: 5000, fetchImpl: impl });
    expect(jobs[0].facts).toMatchObject({
      contract: 'Fixed term',
      grade: 'P-3',
      sectors: ['Education'],
      level: 'Mid-career',
    });
    expect(jobs[0]).not.toHaveProperty('functional_role');
    expect(jobs[0]).not.toHaveProperty('quality_score');
  });

  it('asks the site itself when the origin is empty, as in the browser', async () => {
    const { impl, urls } = fakeFetch([body(range(0, 3), 3)]);
    await loadOpenJobs({ origin: '', timeoutMs: 5000, fetchImpl: impl });
    expect(urls).toEqual(['/api/search/query?size=100&page=1&view=card']);
  });

  it('removes a job repeated across pages and fails when that leaves jobs missing', async () => {
    const { impl } = fakeFetch([body(range(0, 100), 150), body([item(99), ...range(100, 149)], 150)]);
    await expect(loadOpenJobs({ origin: '', timeoutMs: 5000, fetchImpl: impl })).rejects.toThrow('149 of 150');
  });

  it('fails on an empty answer marked ok, which the search gives when its database is unreachable', async () => {
    const { impl } = fakeFetch([body([], 0)]);
    await expect(loadOpenJobs({ origin: '', timeoutMs: 5000, fetchImpl: impl })).rejects.toThrow('no open jobs');
  });

  it('fails when the search has no data source', async () => {
    const { impl } = fakeFetch([body(range(0, 3), 3, 'none')]);
    await expect(loadOpenJobs({ origin: '', timeoutMs: 5000, fetchImpl: impl })).rejects.toThrow('no data source');
  });

  it('retries source=warming on page 1 until ready', async () => {
    let calls = 0;
    const impl = (async () => {
      calls += 1;
      if (calls < 3) {
        return new Response(JSON.stringify(body([], 0, 'warming')), {
          status: 200,
          headers: { 'content-type': 'application/json' },
        });
      }
      return new Response(JSON.stringify(body(range(0, 2), 2)), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      });
    }) as unknown as typeof fetch;
    const jobs = await loadOpenJobs({
      origin: '',
      timeoutMs: 60_000,
      fetchImpl: impl,
      sleepImpl: async () => undefined,
    });
    expect(jobs).toHaveLength(2);
    expect(calls).toBe(3);
  });

  it('throws after warming retry budget on page 1', async () => {
    let calls = 0;
    const impl = (async () => {
      calls += 1;
      return new Response(JSON.stringify(body([], 0, 'warming')), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      });
    }) as unknown as typeof fetch;
    await expect(
      loadOpenJobs({
        origin: '',
        timeoutMs: 60_000,
        fetchImpl: impl,
        sleepImpl: async () => undefined,
      }),
    ).rejects.toThrow(/warming/);
    expect(calls).toBe(13);
  });

  it('fails when a later page errors', async () => {
    const { impl } = fakeFetch([body(range(0, 100), 150), 502]);
    await expect(loadOpenJobs({ origin: '', timeoutMs: 5000, fetchImpl: impl })).rejects.toThrow('502 on page 2');
  });

  it('retries 429 then succeeds', async () => {
    let calls = 0;
    const impl = (async () => {
      calls += 1;
      if (calls === 1) return new Response('slow down', { status: 429, headers: { 'retry-after': '0' } });
      return new Response(JSON.stringify(body(range(0, 2), 2)), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      });
    }) as unknown as typeof fetch;
    const sleeps: number[] = [];
    const jobs = await loadOpenJobs({
      origin: '',
      timeoutMs: 5000,
      fetchImpl: impl,
      sleepImpl: async (ms) => {
        sleeps.push(ms);
      },
    });
    expect(jobs).toHaveLength(2);
    expect(calls).toBe(2);
    expect(sleeps).toEqual([0]);
  });

  it('retries 503 then succeeds', async () => {
    let calls = 0;
    const impl = (async () => {
      calls += 1;
      if (calls === 1) return new Response('unavailable', { status: 503 });
      return new Response(JSON.stringify(body(range(0, 1), 1)), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      });
    }) as unknown as typeof fetch;
    const jobs = await loadOpenJobs({
      origin: '',
      timeoutMs: 5000,
      fetchImpl: impl,
      sleepImpl: async () => undefined,
    });
    expect(jobs).toHaveLength(1);
    expect(calls).toBe(2);
  });

  it('exhausts retries on persistent 429', async () => {
    let calls = 0;
    const impl = (async () => {
      calls += 1;
      return new Response('slow down', { status: 429 });
    }) as unknown as typeof fetch;
    await expect(
      loadOpenJobs({
        origin: '',
        timeoutMs: 5000,
        fetchImpl: impl,
        maxRetries: 2,
        sleepImpl: async () => undefined,
      }),
    ).rejects.toThrow('429 on page 1');
    expect(calls).toBe(3);
  });

  it('does not retry non-transient status codes', async () => {
    let calls = 0;
    const impl = (async () => {
      calls += 1;
      return new Response('nope', { status: 500 });
    }) as unknown as typeof fetch;
    await expect(
      loadOpenJobs({ origin: '', timeoutMs: 5000, fetchImpl: impl, sleepImpl: async () => undefined }),
    ).rejects.toThrow('500 on page 1');
    expect(calls).toBe(1);
  });

  it('computes retry backoff and honours Retry-After', () => {
    expect(retryDelayMs(0, null)).toBe(250);
    expect(retryDelayMs(1, null)).toBe(500);
    expect(retryDelayMs(0, '2')).toBe(2000);
    expect(OPEN_JOBS_MAX_RETRIES).toBe(3);
    expect(OPEN_JOBS_DEV_PARALLEL_CONCURRENCY).toBe(2);
  });

  it('fails when the backend cannot be reached', async () => {
    const { impl } = fakeFetch([new TypeError('fetch failed')]);
    await expect(loadOpenJobs({ origin: '', timeoutMs: 5000, fetchImpl: impl })).rejects.toThrow('fetch failed');
  });

  it('gives up when the time allowed runs out', async () => {
    const slow = ((_url: string, init?: RequestInit) =>
      new Promise((_resolve, reject) => {
        init?.signal?.addEventListener('abort', () => reject(init.signal?.reason));
      })) as unknown as typeof fetch;
    await expect(loadOpenJobs({ origin: '', timeoutMs: 50, fetchImpl: slow })).rejects.toThrow();
  });

  it('fails when a card is present but incomplete (IF-03 silent drop)', async () => {
    const { impl } = fakeFetch([body([...range(0, 2), item(2, { apply_url: null })], 3)]);
    await expect(loadOpenJobs({ origin: '', timeoutMs: 5000, fetchImpl: impl })).rejects.toThrow(
      /dropped 1 of 3 jobs \(incomplete card fields\)/,
    );
  });

  it('fails when org_name is renamed (sabotage / contract drift)', async () => {
    const bad = item(0);
    delete bad.org_name;
    bad.orgName = 'UNICEF';
    const { impl } = fakeFetch([body([bad], 1)]);
    await expect(loadOpenJobs({ origin: '', timeoutMs: 5000, fetchImpl: impl })).rejects.toThrow(
      /incomplete card fields/,
    );
  });

  it('fetches three or more pages in parallel with a bounded concurrency', async () => {
    const pages = [
      body(range(0, 100), 285),
      body(range(100, 200), 285),
      body(range(200, 285), 285),
    ];
    const { impl, urls, maxInFlight } = fakeFetch(pages);
    const jobs = await loadOpenJobs({ origin: 'https://api.example', timeoutMs: 5000, fetchImpl: impl });
    expect(jobs).toHaveLength(285);
    expect(urls).toHaveLength(3);
    expect(urls.some((u) => u.includes('page=1'))).toBe(true);
    expect(urls.filter((u) => !u.includes('page=1')).length).toBe(2);
    expect(maxInFlight()).toBeLessThanOrEqual(OPEN_JOBS_PARALLEL_CONCURRENCY);
  });

  it('honours an explicit lower concurrency override (dev-style)', async () => {
    const pages = [
      body(range(0, 100), 400),
      body(range(100, 200), 400),
      body(range(200, 300), 400),
      body(range(300, 400), 400),
    ];
    const { impl, maxInFlight } = fakeFetch(pages);
    const jobs = await loadOpenJobs({
      origin: 'https://api.example',
      timeoutMs: 5000,
      fetchImpl: impl,
      concurrency: OPEN_JOBS_DEV_PARALLEL_CONCURRENCY,
    });
    expect(jobs).toHaveLength(400);
    expect(maxInFlight()).toBeLessThanOrEqual(OPEN_JOBS_DEV_PARALLEL_CONCURRENCY);
  });

  describe('discovery path (W-57 P2: the sitemap reads the in-memory index)', () => {
    it('asks for discovery=true on every page', async () => {
      const { impl, urls } = fakeFetch([body(range(0, 100), 150, 'index'), body(range(100, 150), 150, 'index')]);
      const jobs = await loadOpenJobs({
        origin: 'https://backend.example',
        timeoutMs: 5000,
        fetchImpl: impl,
        discovery: true,
      });
      expect(jobs).toHaveLength(150);
      expect(urls.sort()).toEqual([
        'https://backend.example/api/search/query?size=100&page=1&view=card&discovery=true',
        'https://backend.example/api/search/query?size=100&page=2&view=card&discovery=true',
      ]);
    });

    it('reads the database path once, without waiting, when the index is warming', async () => {
      const urls: string[] = [];
      const sleeps: number[] = [];
      const impl = (async (url: string) => {
        urls.push(url);
        const payload = url.includes('discovery=true') ? body([], 0, 'warming') : body(range(0, 3), 3, 'db');
        return new Response(JSON.stringify(payload), { status: 200, headers: { 'content-type': 'application/json' } });
      }) as unknown as typeof fetch;
      const jobs = await loadOpenJobs({
        origin: '',
        timeoutMs: 5000,
        fetchImpl: impl,
        discovery: true,
        sleepImpl: async (ms) => {
          sleeps.push(ms);
        },
      });
      expect(jobs).toHaveLength(3);
      expect(urls).toEqual([
        '/api/search/query?size=100&page=1&view=card&discovery=true',
        '/api/search/query?size=100&page=1&view=card',
      ]);
      expect(sleeps).toEqual([]);
    });

    it('falls back when the index answers with an error', async () => {
      const urls: string[] = [];
      const impl = (async (url: string) => {
        urls.push(url);
        const payload = url.includes('discovery=true')
          ? { status: 'error', data: { items: [], total: 0, source: 'none' }, error: 'Search temporarily unavailable' }
          : body(range(0, 2), 2, 'db');
        return new Response(JSON.stringify(payload), { status: 200, headers: { 'content-type': 'application/json' } });
      }) as unknown as typeof fetch;
      const jobs = await loadOpenJobs({ origin: '', timeoutMs: 5000, fetchImpl: impl, discovery: true });
      expect(jobs).toHaveLength(2);
      expect(urls).toHaveLength(2);
    });

    /** Answers discovery requests from `index` and the others from `db`, recording the URLs. */
    function twoPaths(index: (page: number) => unknown, db: (page: number) => unknown) {
      const urls: string[] = [];
      const impl = (async (url: string) => {
        urls.push(url);
        const page = pageFromUrl(url);
        const answer = url.includes('discovery=true') ? index(page) : db(page);
        if (typeof answer === 'number') return new Response('fail', { status: answer });
        return new Response(JSON.stringify(answer), { status: 200, headers: { 'content-type': 'application/json' } });
      }) as unknown as typeof fetch;
      return { impl, urls };
    }

    it('falls back when a later page is warming (a new backend instance mid-load)', async () => {
      const { impl, urls } = twoPaths(
        (page) => (page === 1 ? body(range(0, 100), 150, 'index') : body([], 0, 'warming')),
        (page) => (page === 1 ? body(range(0, 100), 150, 'db') : body(range(100, 150), 150, 'db')),
      );
      const jobs = await loadOpenJobs({ origin: '', timeoutMs: 5000, fetchImpl: impl, discovery: true });
      expect(jobs).toHaveLength(150);
      expect(urls.filter((u) => !u.includes('discovery=true'))).toHaveLength(2);
    });

    it('falls back when the index is swapped between pages (the total changes)', async () => {
      const { impl } = twoPaths(
        (page) => (page === 1 ? body(range(0, 100), 150, 'index') : body(range(100, 149), 149, 'index')),
        (page) => (page === 1 ? body(range(0, 100), 150, 'db') : body(range(100, 150), 150, 'db')),
      );
      const jobs = await loadOpenJobs({ origin: '', timeoutMs: 5000, fetchImpl: impl, discovery: true });
      expect(jobs).toHaveLength(150);
    });

    it('falls back when the index is built but holds no jobs', async () => {
      const { impl } = twoPaths(
        () => body([], 0, 'index'),
        () => body(range(0, 4), 4, 'db'),
      );
      const jobs = await loadOpenJobs({ origin: '', timeoutMs: 5000, fetchImpl: impl, discovery: true });
      expect(jobs).toHaveLength(4);
    });

    it('falls back on an HTTP failure of the index path, and fails if the database path fails too', async () => {
      const ok = twoPaths(
        () => 502,
        () => body(range(0, 2), 2, 'db'),
      );
      expect(await loadOpenJobs({ origin: '', timeoutMs: 5000, fetchImpl: ok.impl, discovery: true })).toHaveLength(2);
      const bad = twoPaths(
        () => 502,
        () => 502,
      );
      await expect(
        loadOpenJobs({ origin: '', timeoutMs: 5000, fetchImpl: bad.impl, discovery: true }),
      ).rejects.toThrow('502 on page 1');
    });

    it('shares one deadline: running out of time is not retried on the database path', async () => {
      const urls: string[] = [];
      const slow = ((url: string, init?: RequestInit) => {
        urls.push(url);
        return new Promise((_resolve, reject) => {
          init?.signal?.addEventListener('abort', () => reject(init.signal?.reason));
        });
      }) as unknown as typeof fetch;
      await expect(
        loadOpenJobs({ origin: '', timeoutMs: 50, fetchImpl: slow, discovery: true }),
      ).rejects.toThrow();
      expect(urls).toHaveLength(1);
    });

    it('is off by default, so other callers keep the database path', async () => {
      const { impl, urls } = fakeFetch([body(range(0, 2), 2)]);
      await loadOpenJobs({ origin: '', timeoutMs: 5000, fetchImpl: impl });
      expect(urls[0]).not.toContain('discovery');
    });

    it('is what the sitemap asks for', () => {
      // T6-06: sitemap uses the light feed loader, not interactive loadOpenJobs paging.
      const source = fs.readFileSync(path.join(__dirname, '../../app/sitemap.ts'), 'utf8');
      expect(source).toContain('loadSitemapJobs');
      expect(source).not.toContain('loadOpenJobs');
    });
  });

  it('fails completeness when parallel pages still leave ids missing', async () => {
    const { impl } = fakeFetch([
      body(range(0, 100), 250),
      body(range(100, 200), 250),
      body(range(200, 240), 250),
    ]);
    await expect(loadOpenJobs({ origin: '', timeoutMs: 5000, fetchImpl: impl })).rejects.toThrow('240 of 250');
  });
});
