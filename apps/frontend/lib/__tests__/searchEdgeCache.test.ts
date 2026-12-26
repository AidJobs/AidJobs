/**
 * @jest-environment node
 *
 * W-1: the public search proxy marks only successful no-text query answers as edge-cacheable.
 */
import { NextRequest } from 'next/server';

process.env.NEXT_PUBLIC_API_URL = 'http://backend.test/api';

import { GET, POST } from '@/app/api/search/[...path]/route';
import { proxyToBackend, statusErrorBody } from '@/lib/backendProxy';
import { ADMIN_SESSION_HEADER } from '@/lib/adminSession';
import {
  SHARED_SEARCH_CACHING,
  hasFreeText,
  sharedSearchCaching,
} from '@/lib/site/searchEdgeCache';

const EDGE_ENV = 'AIDJOBS_EDGE_RATE_SECRET';
const EDGE_SECRET = 'w1-test-edge-secret';
const RID = '0123456789abcdef0123456789abcdef';
const OK_BODY = {
  status: 'ok',
  data: { items: [{ id: 'a' }], total: 1, page: 1, size: 1, source: 'index' },
  error: null,
};

const fetchMock = jest.fn();
const realFetch = global.fetch;

beforeAll(() => {
  global.fetch = fetchMock as unknown as typeof fetch;
});
afterAll(() => {
  global.fetch = realFetch;
});
beforeEach(() => {
  fetchMock.mockReset();
  process.env[EDGE_ENV] = EDGE_SECRET;
  jest.spyOn(console, 'error').mockImplementation(() => undefined);
  jest.spyOn(console, 'warn').mockImplementation(() => undefined);
});
afterEach(() => {
  delete process.env[EDGE_ENV];
  jest.restoreAllMocks();
});

function backend(body: unknown, status = 200) {
  fetchMock.mockImplementation(async () =>
    new Response(typeof body === 'string' ? body : JSON.stringify(body), {
      status,
      headers: { 'content-type': 'application/json', 'x-request-id': RID },
    }),
  );
}

function get(query: string, headers: Record<string, string> = {}, part = 'query') {
  const req = new NextRequest(`https://www.aidjobs.co/api/search/${part}${query}`, { headers });
  return GET(req, { params: Promise.resolve({ path: [part] }) });
}

const BROWSE = '?size=100&page=1&view=card&discovery=true&sort=recommended&facets=true';

describe('hasFreeText', () => {
  it.each([
    ['', false],
    ['?country=US&sector=Health', false],
    ['?q=', false],
    ['?q=%20%20', false],
    ['?Q=water', false],
    ['?q=water', true],
    ['?q=&q=water', true],
    ['?country=US&q=%20water%20', true],
  ])('%s → %s', (query, expected) => {
    expect(hasFreeText(new URLSearchParams(query))).toBe(expected);
  });
});

describe('sharedSearchCaching', () => {
  it('caches an ok answer with items', () => {
    expect(sharedSearchCaching(OK_BODY)).toBe(SHARED_SEARCH_CACHING);
    expect(SHARED_SEARCH_CACHING).toBe('public, s-maxage=60, stale-while-revalidate=300');
  });

  it.each([
    ['warming', { status: 'ok', data: { items: [], source: 'warming' } }],
    ['no data source', { status: 'ok', data: { items: [], source: 'none' } }],
    ['not ok', { status: 'error', data: null, error: 'x' }],
    ['no data', { status: 'ok' }],
    ['no items list', { status: 'ok', data: { source: 'index' } }],
  ])('does not cache %s', (_case, body) => {
    expect(sharedSearchCaching(body)).toBeNull();
  });
});

describe('GET /api/search/query', () => {
  it.each([
    ['browse', BROWSE],
    ['filters only', `${BROWSE}&country=US&sector=Health&deadline=soon&today=2026-12-27`],
    ['empty q', `${BROWSE}&q=`],
    ['blank q', `${BROWSE}&q=%20%20`],
  ])('sends the shared edge cache header for %s', async (_case, query) => {
    backend(OK_BODY);
    const response = await get(query);
    expect(response.status).toBe(200);
    expect(response.headers.get('cache-control')).toBe(SHARED_SEARCH_CACHING);
    expect(await response.json()).toEqual(OK_BODY);
  });

  it.each([
    ['free text', `${BROWSE}&q=water`],
    ['free text with filters', `${BROWSE}&country=US&q=program%20officer`],
    ['second q has text', `${BROWSE}&q=&q=water`],
  ])('keeps today\'s headers (none set) for %s', async (_case, query) => {
    backend(OK_BODY);
    const response = await get(query);
    expect(response.status).toBe(200);
    expect(response.headers.get('cache-control')).toBeNull();
  });

  it.each([429, 500, 503, 404, 422])('does not cache a %i answer', async (status) => {
    backend({ error: 'Rate limit exceeded: 120 per 1 minute' }, status);
    const response = await get(BROWSE);
    expect(response.status).toBe(status);
    expect(response.headers.get('cache-control')).toBeNull();
  });

  it('does not cache an unreachable backend (503) or an unreadable answer (502)', async () => {
    fetchMock.mockRejectedValueOnce(new TypeError('fetch failed'));
    const down = await get(BROWSE);
    expect(down.status).toBe(503);
    expect(down.headers.get('cache-control')).toBeNull();

    backend('<html>not json</html>', 200);
    const unreadable = await get(BROWSE);
    expect(unreadable.status).toBe(502);
    expect(unreadable.headers.get('cache-control')).toBeNull();
  });

  it('does not cache a warming index answer', async () => {
    backend({ status: 'ok', data: { items: [], total: 0, source: 'warming' } });
    const response = await get(BROWSE);
    expect(response.status).toBe(200);
    expect(response.headers.get('cache-control')).toBeNull();
  });

  it('gives every visitor the same cacheable answer and leaks no per-visitor header', async () => {
    backend(OK_BODY);
    const visitors = [
      { 'x-forwarded-for': '203.0.113.10', cookie: 'aidjobs_admin_session=v1.a.b; other=1' },
      { 'x-forwarded-for': '198.51.100.77', cookie: 'theme=dark' },
    ];
    const answers = [];
    for (const headers of visitors) {
      const response = await get(BROWSE, headers);
      answers.push({ headers: [...response.headers.entries()], body: await response.text() });
    }
    expect(answers[0]).toEqual(answers[1]);
    const names = answers[0].headers.map(([name]) => name);
    expect(names).not.toContain('set-cookie');
    expect(names).not.toContain('x-aidjobs-edge-key');
    expect(names).not.toContain('x-aidjobs-client-ip');
    const text = JSON.stringify(answers[0]);
    for (const leaked of [EDGE_SECRET, '203.0.113.10', '198.51.100.77', 'v1.a.b']) {
      expect(text).not.toContain(leaked);
    }
    // The visitor address still reaches the backend for its rate limit; cookies never do.
    for (const [, init] of fetchMock.mock.calls as Array<[string, RequestInit]>) {
      const sent = new Headers(init.headers);
      expect(sent.get('cookie')).toBeNull();
      expect(sent.get(ADMIN_SESSION_HEADER)).toBeNull();
    }
  });
});

describe('other search routes stay uncached', () => {
  it('GET /api/search/facets has no shared header', async () => {
    backend(OK_BODY);
    const response = await get('?country=US', {}, 'facets');
    expect(response.headers.get('cache-control')).toBeNull();
  });

  it('POST /api/search/query has no shared header', async () => {
    backend(OK_BODY);
    const req = new NextRequest('https://www.aidjobs.co/api/search/query', {
      method: 'POST',
      body: JSON.stringify({ size: 1 }),
    });
    const response = await POST(req, { params: Promise.resolve({ path: ['query'] }) });
    expect(response.status).toBe(200);
    expect(response.headers.get('cache-control')).toBeNull();
  });

  it('an admin call never takes the shared header', async () => {
    backend(OK_BODY);
    const session = new NextRequest('https://www.aidjobs.co/api/admin/x', {
      headers: { cookie: 'aidjobs_admin_session=v1.a.b' },
    });
    const response = await proxyToBackend({
      route: 'GET /api/admin/x',
      path: '/api/admin/x',
      session,
      errorBody: statusErrorBody,
      sharedCaching: sharedSearchCaching,
    });
    expect(response.headers.get('cache-control')).toBe('private, no-store');
  });

  it('a no-store public call never takes the shared header', async () => {
    backend(OK_BODY);
    const response = await proxyToBackend({
      route: 'GET /api/x',
      path: '/api/x',
      errorBody: statusErrorBody,
      noStore: true,
      sharedCaching: sharedSearchCaching,
    });
    expect(response.headers.get('cache-control')).toBe('no-store');
  });
});
