/** @jest-environment node */

/**
 * R-2: each landing fetch carries its own tag (not the catalogue-wide one), home and sitemap
 * fetches carry theirs, and the tag a landing fetch carries is the one the revalidate route
 * refreshes for the path the backend sends (backend landings.path_for).
 */
import { HOME_CACHE_TAG, LANDINGS_CACHE_TAG, SITEMAP_CACHE_TAG } from '@/lib/site/catalogueCache';
import { searchDiscoveryPage } from '@/lib/site/discoverySearch';
import { LANDING_KINDS, loadLanding, loadLandingsCatalog, pathFor, type LandingKind } from '@/lib/site/landings';
import { loadSitemapJobCount, loadSitemapJobsRange } from '@/lib/site/loadSitemapJobs';
import { planFromBody } from '@/lib/site/revalidateTargets';

type Init = RequestInit & { next?: { revalidate?: number; tags?: string[] } };

const ORIGIN = 'http://backend.test';
const originalFetch = global.fetch;

function stubFetch(body: unknown, status = 200): jest.Mock {
  const spy = jest.fn(async () => ({
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers(),
    json: async () => body,
  }));
  global.fetch = spy as unknown as typeof fetch;
  return spy;
}

function initOf(spy: jest.Mock, call = 0): Init {
  return spy.mock.calls[call]?.[1] as Init;
}

/** The website path the backend sends for a landing (apps/backend/app/landings.py path_for). */
function backendPath(kind: LandingKind, slug: string): string {
  const prefix: Record<LandingKind, string> = {
    org: '/org/',
    country: '/country/',
    hub: '/hubs/',
    sector: '/sector/',
    function: '/function/',
    role: '/role/',
    state: '/state/',
  };
  return `${prefix[kind]}${slug}`;
}

async function landingTags(kind: LandingKind, slug: string): Promise<string[]> {
  const spy = stubFetch({}, 404);
  await loadLanding(kind, slug, { origin: ORIGIN });
  return initOf(spy).next?.tags ?? [];
}

afterEach(() => {
  global.fetch = originalFetch;
});

describe('R-2 landing fetch tags', () => {
  it('a landing fetch carries its own tag and the full-refresh tag, never the catalogue-wide tag', async () => {
    const spy = stubFetch({}, 404);
    await loadLanding('hub', 'un', { origin: ORIGIN });
    expect(initOf(spy).next).toEqual({ revalidate: 21600, tags: ['landing:/hubs/un', LANDINGS_CACHE_TAG] });
    expect(initOf(spy).next?.tags).not.toContain('catalogue');
  });

  it.each(LANDING_KINDS)('the %s fetch tag is the tag the route refreshes for the backend path', async (kind) => {
    const slug = kind === 'country' ? 'ke' : 'example-slug-1';
    expect(backendPath(kind, slug)).toBe(pathFor(kind, slug));
    const plan = planFromBody(
      JSON.stringify({ schema: 1, scope: 'targeted', landings: [backendPath(kind, slug)], home: false, sitemap: false }),
    );
    expect(plan.scope).toBe('targeted');
    expect(plan.tags).toHaveLength(1);
    expect(await landingTags(kind, slug)).toContain(plan.tags[0]);
  });

  it('a visit with an upper-case slug shares the canonical landing tag (the backend matches slugs case-blind)', async () => {
    expect(await landingTags('country', 'US')).toContain('landing:/country/us');
  });

  it('a changed landing refreshes its fetch but not another landing', async () => {
    const plan = planFromBody(
      JSON.stringify({ schema: 1, scope: 'targeted', landings: ['/country/ke'], home: false, sitemap: false }),
    );
    const ke = await landingTags('country', 'ke');
    const ug = await landingTags('country', 'ug');
    expect(plan.tags.some((t) => ke.includes(t))).toBe(true);
    expect(plan.tags.some((t) => ug.includes(t))).toBe(false);
  });

  it('a full refresh reaches every landing fetch', async () => {
    const plan = planFromBody('');
    expect(plan.scope).toBe('full');
    expect(plan.tags).toContain(LANDINGS_CACHE_TAG);
    expect(await landingTags('org', 'acme')).toContain(LANDINGS_CACHE_TAG);
  });

  it('mock fetchImpl omits next so tests stay uncached', async () => {
    const fetchImpl = jest.fn(async () => ({ ok: false, status: 404, json: async () => ({}) }));
    await loadLanding('hub', 'un', { origin: ORIGIN, fetchImpl: fetchImpl as unknown as typeof fetch });
    expect((fetchImpl.mock.calls[0] as unknown[])[1]).not.toHaveProperty('next');
  });
});

describe('R-2 home and sitemap fetch tags', () => {
  it('server discovery (home, About stats, llms.txt) carries the home tag only', async () => {
    const spy = stubFetch({ status: 'ok', data: { items: [], total: 0, source: 'index' } });
    const done = new AbortController();
    await searchDiscoveryPage({ origin: ORIGIN, timeoutMs: 1000, filters: { discovery: true }, signal: done.signal });
    done.abort(); // clears the page timeout timer
    expect(initOf(spy).next).toEqual({ revalidate: 21600, tags: [HOME_CACHE_TAG] });
  });

  it('the sitemap feed and the landings catalogue list carry the sitemap tag only', async () => {
    const feed = stubFetch({
      status: 'ok',
      data: { items: [{ id: 'a', title: 'Driver', last_seen_at: null }], total: 1, offset: 0, limit: 5000, next_offset: null, source: 'index' },
    });
    await loadSitemapJobCount({ origin: ORIGIN });
    await loadSitemapJobsRange(1, { origin: ORIGIN });
    expect(feed).toHaveBeenCalledTimes(2);
    expect(initOf(feed).next).toEqual({ revalidate: 3600, tags: [SITEMAP_CACHE_TAG] });
    expect(initOf(feed, 1).next).toEqual({ revalidate: 3600, tags: [SITEMAP_CACHE_TAG] });

    const list = stubFetch({ status: 'ok', data: { items: [], index_on: 3 } });
    await loadLandingsCatalog({ origin: ORIGIN });
    expect(initOf(list).next).toEqual({ revalidate: 3600, tags: [SITEMAP_CACHE_TAG] });
  });

  it('home and sitemap tags are refreshed only when the backend says they changed', () => {
    const none = planFromBody(JSON.stringify({ schema: 1, scope: 'targeted', landings: ['/org/a'], home: false, sitemap: false }));
    expect(none.tags).not.toContain(HOME_CACHE_TAG);
    expect(none.tags).not.toContain(SITEMAP_CACHE_TAG);
    const both = planFromBody(JSON.stringify({ schema: 1, scope: 'targeted', landings: [], home: true, sitemap: true }));
    expect(both.tags).toEqual([HOME_CACHE_TAG, SITEMAP_CACHE_TAG]);
  });
});
