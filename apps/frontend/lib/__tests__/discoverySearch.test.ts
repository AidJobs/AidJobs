/** @jest-environment node */

import {
  buildDiscoveryQueryUrl,
  DISCOVERY_PAGE_SIZE,
  localTodayIso,
  mentionsToQueryParams,
  searchDiscoveryPage,
} from '../site/discoverySearch';
import { catalogFromFacets } from '../site/composerSuggest';

describe('buildDiscoveryQueryUrl', () => {
  it('always forces discovery=true and card view with page size', () => {
    const url = buildDiscoveryQueryUrl('', { sort: 'recommended', facets: true, includeOpenCount: true }, 1);
    expect(url).toContain('/api/search/query?');
    expect(url).toContain('discovery=true');
    expect(url).toContain('view=card');
    expect(url).toContain(`size=${DISCOVERY_PAGE_SIZE}`);
    expect(url).toContain('page=1');
    expect(url).toContain('sort=recommended');
    expect(url).toContain('facets=true');
    expect(url).toContain('include_open_count=true');
  });

  it('serialises multi-value filters and mentions', () => {
    const url = buildDiscoveryQueryUrl(
      'https://api.example',
      {
        q: 'MEAL',
        orgs: ['UNICEF', 'Plan'],
        countries: ['KE', '__global'],
        deadlines: ['soon'],
        sectors: ['Education'],
        contract: ['Consultancy'],
        work: ['Remote'],
        mentions: ['org:UNICEF', 'country:KE'],
        day: '2026-12-15',
        today: '2026-12-09',
        sort: 'closing',
      },
      2,
      50,
    );
    expect(url.startsWith('https://api.example/api/search/query?')).toBe(true);
    expect(url).toContain('q=MEAL');
    expect(url).toContain('org=UNICEF');
    expect(url).toContain('org=Plan');
    expect(url).toContain('country=KE');
    expect(url).toContain('country=__global');
    expect(url).toContain('deadline=soon');
    expect(url).toContain('sector=Education');
    expect(url).toContain('contract=Consultancy');
    expect(url).toContain('work=Remote');
    expect(url).toContain('mention=org%3AUNICEF');
    expect(url).toContain('mention=country%3AKE');
    expect(url).toContain('day=2026-12-15');
    expect(url).toContain('today=2026-12-09');
    expect(url).toContain('sort=closing');
    expect(url).toContain('size=50');
    expect(url).toContain('page=2');
  });
});

describe('mentionsToQueryParams + localTodayIso', () => {
  it('formats kind:key and skips empties', () => {
    expect(
      mentionsToQueryParams([
        { kind: 'org', key: 'UNICEF' },
        { kind: '', key: 'x' },
        { kind: 'country', key: 'KE' },
      ]),
    ).toEqual(['org:UNICEF', 'country:KE']);
  });

  it('formats a local ISO day', () => {
    expect(localTodayIso(Date.UTC(2026, 11, 9, 12, 0, 0))).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });
});

describe('searchDiscoveryPage', () => {
  it('returns one page of RawJob cards with facets and open_count', async () => {
    const impl: typeof fetch = async () =>
      new Response(
        JSON.stringify({
          status: 'ok',
          data: {
            items: [
              {
                id: 'a',
                title: 'Officer',
                org_name: 'UNICEF',
                location_raw: 'Nairobi',
                country_iso: 'KE',
                is_remote: false,
                deadline: '2026-12-20',
                apply_url: 'https://example.org/a',
                last_seen_at: '2026-12-01T00:00:00Z',
                org_type: 'un',
                facts: { sectors: ['Education'] },
              },
            ],
            total: 42,
            page: 1,
            size: 100,
            source: 'index',
            facets: { org: { UNICEF: 12 }, sector: { Education: 5 } },
            open_count: 2000,
          },
          error: null,
        }),
        { status: 200, headers: { 'content-type': 'application/json' } },
      );

    const result = await searchDiscoveryPage({
      origin: '',
      timeoutMs: 5000,
      fetchImpl: impl,
      filters: { discovery: true, sort: 'recommended', facets: true, includeOpenCount: true },
    });
    expect(result.source).toBe('index');
    expect(result.total).toBe(42);
    expect(result.open_count).toBe(2000);
    expect(result.items).toHaveLength(1);
    expect(result.items[0]).toMatchObject({ id: 'a', title: 'Officer', org: 'UNICEF' });
    expect(result.facets.org.UNICEF).toBe(12);
  });

  it('rejects source=none immediately and non-ok status', async () => {
    await expect(
      searchDiscoveryPage({
        origin: '',
        timeoutMs: 5000,
        fetchImpl: async () =>
          new Response(JSON.stringify({ status: 'ok', data: { items: [], total: 0, source: 'none' } }), {
            status: 200,
          }),
      }),
    ).rejects.toThrow(/no data source/);

    await expect(
      searchDiscoveryPage({
        origin: '',
        timeoutMs: 5000,
        fetchImpl: async () => new Response('nope', { status: 502 }),
        maxRetries: 0,
      }),
    ).rejects.toThrow(/502/);
  });

  it('does not retry 429 (T6-04)', async () => {
    let calls = 0;
    await expect(
      searchDiscoveryPage({
        origin: '',
        timeoutMs: 5000,
        maxRetries: 3,
        sleepImpl: async () => undefined,
        fetchImpl: async () => {
          calls += 1;
          return new Response('slow down', { status: 429 });
        },
      }),
    ).rejects.toThrow(/429/);
    expect(calls).toBe(1);
  });

  it('retries 503 then succeeds', async () => {
    let calls = 0;
    const job = {
      id: 'a',
      title: 'Officer',
      org_name: 'UNICEF',
      apply_url: 'https://example.org/a',
      facts: {},
    };
    const result = await searchDiscoveryPage({
      origin: '',
      timeoutMs: 5000,
      maxRetries: 2,
      sleepImpl: async () => undefined,
      fetchImpl: async () => {
        calls += 1;
        if (calls === 1) return new Response('unavailable', { status: 503 });
        return new Response(
          JSON.stringify({
            status: 'ok',
            data: { items: [job], total: 1, page: 1, size: 100, source: 'index', facets: {}, open_count: 1 },
          }),
          { status: 200 },
        );
      },
    });
    expect(calls).toBe(2);
    expect(result.items[0]?.id).toBe('a');
  });

  it('retries source=warming until index is ready', async () => {
    let calls = 0;
    const sleeps: number[] = [];
    const job = {
      id: 'a',
      title: 'Officer',
      org_name: 'UNICEF',
      apply_url: 'https://example.org/a',
      facts: {},
    };
    const result = await searchDiscoveryPage({
      origin: '',
      timeoutMs: 60_000,
      sleepImpl: async (ms) => {
        sleeps.push(ms);
      },
      fetchImpl: async () => {
        calls += 1;
        if (calls < 3) {
          return new Response(
            JSON.stringify({ status: 'ok', data: { items: [], total: 0, source: 'warming' } }),
            { status: 200 },
          );
        }
        return new Response(
          JSON.stringify({
            status: 'ok',
            data: { items: [job], total: 1, page: 1, size: 100, source: 'index', facets: {}, open_count: 10 },
          }),
          { status: 200 },
        );
      },
    });
    expect(calls).toBe(3);
    expect(sleeps).toEqual([2500, 2500]);
    expect(result.total).toBe(1);
    expect(result.items[0]?.id).toBe('a');
  });

  it('throws after warming retry budget is exhausted', async () => {
    let calls = 0;
    await expect(
      searchDiscoveryPage({
        origin: '',
        timeoutMs: 60_000,
        sleepImpl: async () => undefined,
        fetchImpl: async () => {
          calls += 1;
          return new Response(
            JSON.stringify({ status: 'ok', data: { items: [], total: 0, source: 'warming' } }),
            { status: 200 },
          );
        },
      }),
    ).rejects.toThrow(/warming/);
    // First attempt + WARMING_MAX_ATTEMPTS retries after sleep = 13 fetches.
    expect(calls).toBe(13);
  });

  describe('answered_at (W-1)', () => {
    const okBody = JSON.stringify({
      status: 'ok',
      data: { items: [], total: 0, page: 1, size: 100, source: 'index', facets: {}, open_count: 0 },
    });
    const run = (headers: Record<string, string>) =>
      searchDiscoveryPage({
        origin: '',
        timeoutMs: 5000,
        fetchImpl: async () => new Response(okBody, { status: 200, headers }),
      });

    it('reads the backend answer time from its Date header', async () => {
      const result = await run({ date: 'Sat, 26 Dec 2026 20:43:25 GMT' });
      expect(result.answered_at).toBe(Date.UTC(2026, 11, 26, 20, 43, 25));
    });

    it.each([
      ['missing', {}],
      ['unparseable', { date: 'not a date' }],
    ])('is null when the Date header is %s', async (_case, headers) => {
      expect((await run(headers)).answered_at).toBeNull();
    });
  });
});

describe('catalogFromFacets', () => {
  it('builds composer entries from facet maps without a job dump', () => {
    const catalog = catalogFromFacets({
      org: { UNICEF: 3 },
      country: { KE: 2, __global: 1 },
      sector: { Education: 4 },
      role: { Officer: 2 },
      function: { Programme: 1 },
      hub: { un: 3 },
      contract: { Consultancy: 1, __none: 9 },
      title: { Protection: 5 },
      work: { Remote: 7 },
    });
    expect(catalog.find((e) => e.kind === 'org' && e.key === 'UNICEF')?.count).toBe(3);
    expect(catalog.find((e) => e.kind === 'country' && e.key === 'KE')).toBeTruthy();
    expect(catalog.find((e) => e.kind === 'country' && e.key === '__global')).toBeUndefined();
    expect(catalog.find((e) => e.kind === 'hub' && e.key === 'un')).toBeTruthy();
    expect(catalog.find((e) => e.kind === 'contract' && e.key === '__none')).toBeUndefined();
    expect(catalog.find((e) => e.kind === 'work' && e.key === 'Remote')?.count).toBe(7);
    expect(catalog.find((e) => e.kind === 'title' && e.label === 'Protection')?.count).toBe(5);
  });
});
