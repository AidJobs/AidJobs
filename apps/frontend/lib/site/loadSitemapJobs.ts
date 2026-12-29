/**
 * T6-06: load open jobs from the light sitemap feed (`GET /api/sitemap/jobs`).
 * Does not use interactive `loadOpenJobs` / search paging (5k hard cap).
 */

import { edgeRateHeaders } from './edgeRateHeaders';
import { sitemapNext } from './catalogueCache';
import { backendOrigin } from './loadJobs';

/** Max URLs per job sitemap file (debt T6-06; Google allows 50k). */
export const SITEMAP_JOBS_PER_FILE = 10_000;

/** Default / max page size for the backend feed. */
export const SITEMAP_FEED_PAGE_SIZE = 5_000;

export const SITEMAP_FEED_TIMEOUT_MS = 55_000;

export type SitemapJob = {
  id: string;
  title: string;
  last_seen_at: string | null;
};

export type SitemapFeedPage = {
  items: SitemapJob[];
  total: number;
  offset: number;
  limit: number;
  next_offset: number | null;
  source: string;
};

type FeedBody = {
  status?: unknown;
  data?: {
    items?: unknown;
    total?: unknown;
    offset?: unknown;
    limit?: unknown;
    next_offset?: unknown;
    source?: unknown;
  } | null;
};

export type LoadSitemapOptions = {
  origin?: string;
  timeoutMs?: number;
  pageSize?: number;
  fetchImpl?: typeof fetch;
  sleepImpl?: (ms: number, signal: AbortSignal) => Promise<void>;
  /** Max warming / 503 retries (default 3). */
  maxRetries?: number;
};

const text = (v: unknown): string | null => (typeof v === 'string' && v.trim() ? v : null);

function timeoutSignal(ms: number): AbortSignal {
  if (typeof AbortSignal.timeout === 'function') return AbortSignal.timeout(ms);
  const controller = new AbortController();
  setTimeout(() => controller.abort(new Error('timed out')), ms);
  return controller.signal;
}

function defaultSleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(signal.reason instanceof Error ? signal.reason : new Error('aborted'));
      return;
    }
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      clearTimeout(timer);
      reject(signal.reason instanceof Error ? signal.reason : new Error('aborted'));
    };
    signal.addEventListener('abort', onAbort, { once: true });
  });
}

function parseItem(raw: unknown): SitemapJob | null {
  if (!raw || typeof raw !== 'object') return null;
  const row = raw as Record<string, unknown>;
  const id = text(row.id);
  if (!id) return null;
  const title = text(row.title) ?? '';
  const last = text(row.last_seen_at);
  return { id, title, last_seen_at: last };
}

function assertFeedPage(body: FeedBody): SitemapFeedPage {
  const data = body.data;
  if (body.status !== 'ok' || !data || !Array.isArray(data.items)) {
    throw new Error('sitemap feed returned no data');
  }
  if (data.source === 'warming') {
    throw new Error('sitemap feed warming');
  }
  if (data.source !== 'index' && data.source !== undefined && data.source !== null) {
    // Unknown source treated as not ready.
    throw new Error(`sitemap feed source=${String(data.source)}`);
  }
  if (typeof data.total !== 'number' || !Number.isFinite(data.total) || data.total < 0) {
    throw new Error('sitemap feed reported invalid total');
  }
  const items: SitemapJob[] = [];
  for (const raw of data.items) {
    const job = parseItem(raw);
    if (job) items.push(job);
  }
  const offset = typeof data.offset === 'number' ? data.offset : 0;
  const limit = typeof data.limit === 'number' ? data.limit : items.length;
  const next_offset =
    data.next_offset === null || data.next_offset === undefined
      ? null
      : typeof data.next_offset === 'number'
        ? data.next_offset
        : null;
  return {
    items,
    total: data.total,
    offset,
    limit,
    next_offset,
    source: typeof data.source === 'string' ? data.source : 'index',
  };
}

async function fetchFeedPage(
  origin: string,
  offset: number,
  limit: number,
  signal: AbortSignal,
  fetchImpl: typeof fetch,
  maxRetries: number,
  sleepImpl: (ms: number, signal: AbortSignal) => Promise<void>,
): Promise<SitemapFeedPage> {
  let attempt = 0;
  for (;;) {
    if (signal.aborted) {
      throw signal.reason instanceof Error ? signal.reason : new Error('aborted');
    }
    const url = `${origin}/api/sitemap/jobs?offset=${offset}&limit=${limit}`;
    const serverIsr = fetchImpl === fetch && typeof window === 'undefined';
    const init: RequestInit & { next?: { revalidate: number; tags: string[] } } = {
      signal,
      headers: await edgeRateHeaders(
        { accept: 'application/json' },
        serverIsr ? { omitClientIp: true } : undefined,
      ),
    };
    if (fetchImpl === fetch) init.next = sitemapNext();
    const res = await fetchImpl(url, init);
    if (!res.ok) {
      // Retry 503 only — never 429 (T6-04 stampede).
      const retryable = res.status === 503;
      if (!retryable || attempt >= maxRetries) {
        throw new Error(`sitemap feed answered ${res.status}`);
      }
      await sleepImpl(Math.min(250 * 2 ** attempt, 4_000), signal);
      attempt += 1;
      continue;
    }
    const body = (await res.json()) as FeedBody;
    try {
      return assertFeedPage(body);
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      if (message.includes('warming') && attempt < maxRetries) {
        await sleepImpl(2_500, signal);
        attempt += 1;
        continue;
      }
      throw error;
    }
  }
}

/**
 * Every open job from the sitemap feed. Throws on warming exhausted, incomplete
 * pages, or ready-zero (caller alerts then rethrows / soft-fails). The sitemap routes use
 * `loadSitemapJobCount` and `loadSitemapJobsRange` (R-4); this is the whole-list walk.
 */
export async function loadSitemapJobs(options: LoadSitemapOptions = {}): Promise<SitemapJob[]> {
  const origin = (options.origin ?? backendOrigin()).replace(/\/+$/, '');
  const timeoutMs = options.timeoutMs ?? SITEMAP_FEED_TIMEOUT_MS;
  const pageSize = Math.max(1, Math.min(SITEMAP_FEED_PAGE_SIZE, options.pageSize ?? SITEMAP_FEED_PAGE_SIZE));
  const fetchImpl = options.fetchImpl ?? fetch;
  const sleepImpl = options.sleepImpl ?? defaultSleep;
  const maxRetries = options.maxRetries ?? 3;
  const signal = timeoutSignal(timeoutMs);

  const first = await fetchFeedPage(origin, 0, pageSize, signal, fetchImpl, maxRetries, sleepImpl);
  if (first.total === 0 || (first.items.length === 0 && first.source === 'index')) {
    throw new Error('sitemap feed ready with zero open jobs');
  }

  const byId = new Map<string, SitemapJob>();
  for (const job of first.items) byId.set(job.id, job);

  let nextOffset = first.next_offset;
  while (nextOffset !== null) {
    const page = await fetchFeedPage(origin, nextOffset, pageSize, signal, fetchImpl, maxRetries, sleepImpl);
    if (page.total !== first.total) {
      throw new Error(`sitemap feed total changed (${first.total} → ${page.total})`);
    }
    for (const job of page.items) byId.set(job.id, job);
    if (page.items.length === 0) {
      throw new Error('sitemap feed returned an empty page before completion');
    }
    nextOffset = page.next_offset;
  }

  if (byId.size !== first.total) {
    throw new Error(`sitemap feed incomplete: got ${byId.size} of ${first.total}`);
  }

  // Stable order by id (matches backend).
  return Array.from(byId.values()).sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
}

/** One feed reader bound to a call's options and timeout. */
function feedReader(options: LoadSitemapOptions) {
  const origin = (options.origin ?? backendOrigin()).replace(/\/+$/, '');
  const pageSize = Math.max(1, Math.min(SITEMAP_FEED_PAGE_SIZE, options.pageSize ?? SITEMAP_FEED_PAGE_SIZE));
  const fetchImpl = options.fetchImpl ?? fetch;
  const sleepImpl = options.sleepImpl ?? defaultSleep;
  const maxRetries = options.maxRetries ?? 3;
  const signal = timeoutSignal(options.timeoutMs ?? SITEMAP_FEED_TIMEOUT_MS);
  const read = async (offset: number, limit: number): Promise<SitemapFeedPage> => {
    const page = await fetchFeedPage(origin, offset, limit, signal, fetchImpl, maxRetries, sleepImpl);
    if (page.offset !== offset) {
      throw new Error(`sitemap feed answered offset ${page.offset} for ${offset}`);
    }
    return page;
  };
  return { pageSize, read };
}

function assertReadyJobs(page: SitemapFeedPage): void {
  if (page.total === 0 || (page.offset === 0 && page.items.length === 0)) {
    throw new Error('sitemap feed ready with zero open jobs');
  }
}

/**
 * R-4: the number of open jobs, from a one-item page, so the list of child sitemaps is known
 * without loading the jobs.
 */
export async function loadSitemapJobCount(options: LoadSitemapOptions = {}): Promise<number> {
  const page = await feedReader(options).read(0, 1);
  assertReadyJobs(page);
  return page.total;
}

/**
 * R-4: the jobs of child sitemap `sitemapId` (n >= 1), fetched from that child's range only.
 * Empty when the catalogue shrank below the range since the children were listed.
 */
export async function loadSitemapJobsRange(
  sitemapId: number,
  options: LoadSitemapOptions = {},
): Promise<SitemapJob[]> {
  if (!Number.isSafeInteger(sitemapId) || sitemapId < 1) {
    throw new Error(`invalid sitemap id: ${sitemapId}`);
  }
  const start = (sitemapId - 1) * SITEMAP_JOBS_PER_FILE;
  const stop = start + SITEMAP_JOBS_PER_FILE;
  const { pageSize, read } = feedReader(options);

  let offset = start;
  const first = await read(offset, Math.min(pageSize, stop - offset));
  assertReadyJobs(first);
  if (start >= first.total) return [];
  const end = Math.min(stop, first.total);

  const jobs: SitemapJob[] = [];
  let page = first;
  for (;;) {
    if (page.items.length === 0) {
      throw new Error('sitemap feed returned an empty page before completion');
    }
    for (const job of page.items) {
      const previous = jobs[jobs.length - 1];
      if (previous && job.id <= previous.id) {
        throw new Error('sitemap feed is out of id order');
      }
      jobs.push(job);
    }
    const reached = offset + page.items.length;
    if (reached > Math.min(end, offset + pageSize)) {
      throw new Error(`sitemap feed sent more jobs than were asked for after ${offset}`);
    }
    if (reached === end) break;
    if (page.next_offset !== reached) {
      throw new Error(`sitemap feed incomplete: got ${jobs.length} of ${end - start}`);
    }
    offset = reached;
    page = await read(offset, Math.min(pageSize, stop - offset));
    if (page.total !== first.total) {
      throw new Error(`sitemap feed total changed (${first.total} → ${page.total})`);
    }
  }
  return jobs;
}

/** How many sitemap files for jobs (excludes static id 0). */
export function jobSitemapFileCount(jobCount: number): number {
  if (jobCount <= 0) return 0;
  return Math.ceil(jobCount / SITEMAP_JOBS_PER_FILE);
}

/** Slice jobs for sitemap id `n` where n >= 1 (id 0 is static+landings). */
export function jobsForSitemapId(jobs: SitemapJob[], sitemapId: number): SitemapJob[] {
  if (sitemapId < 1) return [];
  const start = (sitemapId - 1) * SITEMAP_JOBS_PER_FILE;
  return jobs.slice(start, start + SITEMAP_JOBS_PER_FILE);
}

/** `{ id }` list for `generateSitemaps`: 0 = static+landings, 1…N = job chunks. */
export function sitemapIdList(jobCount: number): Array<{ id: number }> {
  const jobFiles = jobSitemapFileCount(jobCount);
  return Array.from({ length: 1 + jobFiles }, (_, i) => ({ id: i }));
}
