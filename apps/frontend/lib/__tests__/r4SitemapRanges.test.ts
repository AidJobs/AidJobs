/**
 * @jest-environment node
 */

/**
 * R-4: the sitemap index asks the feed for the count only, and each child sitemap fetches only
 * its own range. The fake feed answers exactly the fields the pre-R-4 backend answers.
 */
import sitemap, { generateSitemaps } from '@/app/sitemap';
import { GET as sitemapIndex } from '@/app/sitemap-index.xml/route';
import { SITEMAP_CACHE_TAG } from '@/lib/site/catalogueCache';
import { jobPath } from '@/lib/site/jobPath';
import {
  loadSitemapJobCount,
  loadSitemapJobsRange,
  SITEMAP_JOBS_PER_FILE,
  sitemapIdList,
  type SitemapJob,
} from '@/lib/site/loadSitemapJobs';
import { SITE_URL } from '@/lib/site/siteUrl';

type Init = RequestInit & { next?: { revalidate?: number; tags?: string[] } };
type FeedData = {
  items: SitemapJob[];
  total: number;
  offset: number;
  limit: number;
  next_offset: number | null;
  source: string;
};

const ORIGIN = 'http://backend.test';
const originalFetch = global.fetch;
const originalApi = process.env.NEXT_PUBLIC_API_URL;

function jobsOf(n: number): SitemapJob[] {
  return Array.from({ length: n }, (_, i) => ({
    id: `00000000-0000-4000-8000-${String(i).padStart(12, '0')}`,
    title: `Job ${i}`,
    last_seen_at: i % 2 ? '2026-12-01T00:00:00+00:00' : null,
  }));
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

/** query_sitemap_jobs as the backend answered it before R-4. */
function preR4Answer(jobs: SitemapJob[], offset: number, limit: number): FeedData {
  const items = jobs.slice(offset, offset + limit);
  return {
    items,
    total: jobs.length,
    offset,
    limit,
    next_offset: offset + items.length < jobs.length ? offset + items.length : null,
    source: 'index',
  };
}

function fakeFeed(
  initial: SitemapJob[],
  edit?: (data: FeedData, call: number) => FeedData | Response,
) {
  const state = { jobs: initial };
  const asked: Array<{ offset: number; limit: number; init: Init | undefined }> = [];
  const other: string[] = [];
  const impl = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const url = new URL(String(input));
    if (url.pathname !== '/api/sitemap/jobs') {
      other.push(url.pathname);
      if (url.pathname === '/api/sitemap/anomaly') {
        return json({ status: 'ok', data: { delivery: 'log_only', http_status: null } });
      }
      asked.push({ offset: -1, limit: -1, init: init as Init });
      return json({ status: 'ok', data: { items: [], index_on: 3 } });
    }
    const offset = Number(url.searchParams.get('offset'));
    const limit = Number(url.searchParams.get('limit'));
    asked.push({ offset, limit, init: init as Init });
    const data = preR4Answer(state.jobs, offset, limit);
    const answer = edit ? edit(data, asked.length) : data;
    return answer instanceof Response ? answer : json({ status: 'ok', data: answer });
  };
  const fetchImpl = impl as typeof fetch;
  return {
    state,
    asked,
    other,
    fetchImpl,
    options: { origin: ORIGIN, fetchImpl, sleepImpl: async () => {} },
  };
}

beforeEach(() => {
  process.env.NEXT_PUBLIC_API_URL = ORIGIN;
});

afterEach(() => {
  global.fetch = originalFetch;
  if (originalApi === undefined) delete process.env.NEXT_PUBLIC_API_URL;
  else process.env.NEXT_PUBLIC_API_URL = originalApi;
});

const child = (id: number) => sitemap({ id: Promise.resolve(String(id)) });

describe('R-4 count and ranges', () => {
  it('learns the number of jobs from one single-item request', async () => {
    const feed = fakeFeed(jobsOf(25_000));
    expect(await loadSitemapJobCount(feed.options)).toBe(25_000);
    expect(feed.asked.map(({ offset, limit }) => [offset, limit])).toEqual([[0, 1]]);
  });

  it('a child asks only for its own two pages', async () => {
    const jobs = jobsOf(25_000);
    const feed = fakeFeed(jobs);
    expect(await loadSitemapJobsRange(2, feed.options)).toEqual(jobs.slice(10_000, 20_000));
    expect(feed.asked.map(({ offset, limit }) => [offset, limit])).toEqual([
      [10_000, 5_000],
      [15_000, 5_000],
    ]);
  });

  it.each([1, 4_999, 5_000, 5_001, 10_000, 10_001, 23_456])(
    'the children cover all %i jobs exactly once in order',
    async (n) => {
      const jobs = jobsOf(n);
      const feed = fakeFeed(jobs);
      const ids = sitemapIdList(await loadSitemapJobCount(feed.options)).slice(1);
      const all: SitemapJob[] = [];
      for (const { id } of ids) {
        const range = await loadSitemapJobsRange(id, feed.options);
        expect(range).toEqual(jobs.slice((id - 1) * 10_000, id * 10_000));
        all.push(...range);
      }
      expect(all).toEqual(jobs);
    },
  );

  it('a page size that does not divide the child stops at the end of the range', async () => {
    const jobs = jobsOf(21_000);
    const feed = fakeFeed(jobs);
    const range = await loadSitemapJobsRange(2, { ...feed.options, pageSize: 4_000 });
    expect(range).toEqual(jobs.slice(10_000, 20_000));
    expect(feed.asked.map(({ offset, limit }) => [offset, limit])).toEqual([
      [10_000, 4_000],
      [14_000, 4_000],
      [18_000, 2_000],
    ]);
  });
});

describe('R-4 when the count changes after the children were listed', () => {
  it('a last child that emptied is an empty sitemap, not an anomaly', async () => {
    const feed = fakeFeed(jobsOf(10_005));
    global.fetch = feed.fetchImpl;
    expect(await generateSitemaps()).toEqual([{ id: 0 }, { id: 1 }, { id: 2 }]);
    feed.state.jobs = feed.state.jobs.slice(0, 9_990);
    expect(await child(2)).toEqual([]);
    expect(feed.other).not.toContain('/api/sitemap/anomaly');
    expect(await child(1)).toHaveLength(9_990);
  });

  it('a growing catalogue keeps each child in its range and lists the new child next', async () => {
    const jobs = jobsOf(10_003);
    const feed = fakeFeed(jobs.slice(0, 9_998));
    global.fetch = feed.fetchImpl;
    expect(await generateSitemaps()).toEqual([{ id: 0 }, { id: 1 }]);
    feed.state.jobs = jobs;
    expect(await child(1)).toHaveLength(SITEMAP_JOBS_PER_FILE);
    expect(await generateSitemaps()).toEqual([{ id: 0 }, { id: 1 }, { id: 2 }]);
    expect((await child(2)).map((e) => e.url)).toEqual(
      jobs.slice(10_000).map((j) => `${SITE_URL}${jobPath(j.title, j.id)}`),
    );
  });
});

describe('R-4 keeps the feed checks', () => {
  const jobs = jobsOf(15_000);

  async function fails(edit: (data: FeedData, call: number) => FeedData, message: RegExp, id = 1) {
    const feed = fakeFeed(jobs, edit);
    await expect(loadSitemapJobsRange(id, feed.options)).rejects.toThrow(message);
  }

  it('rejects a count that changes between the pages of one child', () =>
    fails((d, call) => (call === 2 ? { ...d, total: d.total + 1 } : d), /total changed/));

  it('rejects a range that ends early', () =>
    fails((d) => ({ ...d, items: d.items.slice(0, 10), next_offset: null }), /incomplete/));

  it('rejects a next offset that skips jobs', () =>
    fails((d, call) => (call === 1 ? { ...d, next_offset: 6_000 } : d), /incomplete/));

  it('rejects a page with more jobs than were asked for', async () => {
    const more = /sent more jobs than were asked for/;
    await fails((d) => ({ ...d, items: jobs.slice(0, 10_000), next_offset: 10_000 }), more);
    await fails((d) => ({ ...d, items: jobs.slice(0, 5_001), next_offset: 5_001 }), more);
    await fails((d, call) => (call === 2 ? { ...d, items: jobs.slice(5_000, 10_001), next_offset: 10_001 } : d), more);
    await fails((d) => ({ ...d, items: jobs.slice(10_000 - 1), next_offset: null }), more, 2);
  });

  it('rejects an empty page inside the range', () =>
    fails((d, call) => (call === 2 ? { ...d, items: [] } : d), /empty page/));

  it('rejects an answer for another offset', () =>
    fails((d) => ({ ...d, offset: 0 }), /offset/, 2));

  it('rejects repeated or unordered ids', async () => {
    await fails((d, call) => (call === 2 ? { ...d, items: jobs.slice(0, 5_000) } : d), /order/);
    await fails((d) => ({ ...d, items: [...d.items].reverse() }), /order/);
  });

  it('treats a ready zero as an anomaly for the count and for every child', async () => {
    const feed = fakeFeed([]);
    await expect(loadSitemapJobCount(feed.options)).rejects.toThrow(/ready with zero/);
    await expect(loadSitemapJobsRange(1, feed.options)).rejects.toThrow(/ready with zero/);
    await expect(loadSitemapJobsRange(3, feed.options)).rejects.toThrow(/ready with zero/);
    global.fetch = feed.fetchImpl;
    await expect(child(3)).rejects.toThrow(/ready with zero/);
    expect(feed.other).toContain('/api/sitemap/anomaly');
  });

  it('treats an empty first item with a positive total as before', async () => {
    const feed = fakeFeed(jobs, (d) => ({ ...d, items: [] }));
    await expect(loadSitemapJobCount(feed.options)).rejects.toThrow(/ready with zero/);
    await expect(loadSitemapJobsRange(1, feed.options)).rejects.toThrow(/ready with zero/);
  });

  it.each([
    ['count', (o: Parameters<typeof loadSitemapJobCount>[0]) => loadSitemapJobCount(o)],
    ['child', (o: Parameters<typeof loadSitemapJobCount>[0]) => loadSitemapJobsRange(2, o)],
  ])('retries warming and 503 for the %s, and not 429', async (_name, load) => {
    const warming = fakeFeed(jobs, (d) => ({ ...d, items: [], total: 0, source: 'warming' }));
    await expect(load({ ...warming.options, maxRetries: 2 })).rejects.toThrow(/warming/);
    expect(warming.asked).toHaveLength(3);

    const busy = fakeFeed(jobs, (d, call) => (call === 1 ? new Response('x', { status: 503 }) : d));
    await load(busy.options);
    expect(busy.asked[0].offset).toBe(busy.asked[1].offset);

    const limited = fakeFeed(jobs, () => new Response('x', { status: 429 }));
    await expect(load(limited.options)).rejects.toThrow(/429/);
    expect(limited.asked).toHaveLength(1);
  });

  it('refuses ids that are not whole child numbers', async () => {
    global.fetch = fakeFeed(jobs).fetchImpl;
    await expect(sitemap({ id: Promise.resolve('1.5') })).rejects.toThrow(/invalid sitemap id/);
  });
});

describe('R-4 routes and the R-2 sitemap tag', () => {
  it('the routes fetch the count and the range only, every fetch tagged catalogue-sitemap', async () => {
    const jobs = jobsOf(12_000);
    const feed = fakeFeed(jobs);
    global.fetch = feed.fetchImpl;

    const index = await (await sitemapIndex()).text();
    expect(index).toContain('/sitemap/2.xml');
    expect(index).not.toContain('/sitemap/3.xml');
    expect(feed.asked.map(({ offset, limit }) => [offset, limit])).toEqual([[0, 1]]);

    await generateSitemaps();
    await child(0);
    const last = await child(2);
    expect(last).toHaveLength(2_000);
    expect(feed.asked.slice(3).map(({ offset, limit }) => [offset, limit])).toEqual([[10_000, 5_000]]);
    for (const { init } of feed.asked) {
      expect(init?.next).toEqual({ revalidate: 3600, tags: [SITEMAP_CACHE_TAG] });
    }
  });
});
