import type { RawJob } from './jobs';
import { EMPTY_FACTS, parseFacts } from './facts';

/** The backend's page-size limit for `/api/search/query`. */
export const PAGE_SIZE = 100;
const MAX_PAGES = 50;

/** Parallel fetches for pages 2+ while page 1 runs alone for `total` (production / test). */
export const OPEN_JOBS_PARALLEL_CONCURRENCY = 6;

/** Gentler parallel fetches in `next dev` so local boot does not knock over free Render. */
export const OPEN_JOBS_DEV_PARALLEL_CONCURRENCY = 2;

/** Default server timeout for all pages together (under Vercel `maxDuration` 60s). */
export const OPEN_JOBS_TIMEOUT_MS = 55_000;

/** Retries after the first attempt for transient upstream answers. */
export const OPEN_JOBS_MAX_RETRIES = 3;

/**
 * After Render cold start the UX-11 index answers `source=warming` until rebuild finishes.
 * Poll the same search URL (not healthz) with a fixed delay; ~12 × 2.5s ≈ 30s cap.
 */
export const WARMING_RETRY_DELAY_MS = 2500;
export const WARMING_MAX_ATTEMPTS = 12;

const RETRYABLE_STATUSES = new Set([429, 503]);

type SearchItem = {
  id?: unknown;
  title?: unknown;
  org_name?: unknown;
  location_raw?: unknown;
  country_iso?: unknown;
  is_remote?: unknown;
  deadline?: unknown;
  apply_url?: unknown;
  last_seen_at?: unknown;
  org_type?: unknown;
  facts?: unknown;
};

type SearchBody = {
  status?: unknown;
  data?: { items?: unknown; total?: unknown; source?: unknown } | null;
};

const text = (v: unknown): string | null => (typeof v === 'string' && v.trim() ? v : null);

function toRawJob(item: SearchItem): RawJob | null {
  const id = text(item.id);
  const title = text(item.title);
  const org = text(item.org_name);
  const applyUrl = text(item.apply_url);
  if (!id || !title || !org || !applyUrl) return null;
  return {
    id,
    title,
    org,
    location: text(item.location_raw),
    country_iso: text(item.country_iso),
    is_remote: item.is_remote === true,
    deadline: text(item.deadline)?.slice(0, 10) ?? null,
    apply_url: applyUrl,
    last_seen_at: text(item.last_seen_at),
    // Whitelist: org_type (hubs) + facts; strip every other enrichment field.
    org_type: text(item.org_type),
    facts: parseFacts(item.facts) ?? EMPTY_FACTS,
  };
}

export function backendOrigin(): string {
  return (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000').replace(/\/api\/?$/, '').replace(/\/+$/, '');
}

/** Parallel page fetches: 2 in development, 6 otherwise (override via `LoadOptions.concurrency`). */
export function openJobsParallelConcurrency(): number {
  return process.env.NODE_ENV === 'development'
    ? OPEN_JOBS_DEV_PARALLEL_CONCURRENCY
    : OPEN_JOBS_PARALLEL_CONCURRENCY;
}

export type LoadOptions = {
  /** Backend origin on the server; '' in the browser, which goes through the site's `/api/search` rewrite. */
  origin: string;
  /** Time allowed for all pages together. */
  timeoutMs: number;
  fetchImpl?: typeof fetch;
  /** Override parallel page fetches (defaults from `openJobsParallelConcurrency`). */
  concurrency?: number;
  /** Override retries for 429/503 (default `OPEN_JOBS_MAX_RETRIES`). */
  maxRetries?: number;
  /** Injectable delay for tests (default real sleep). */
  sleepImpl?: (ms: number, signal: AbortSignal) => Promise<void>;
  /**
   * Read the pages from the backend's in-memory index (`discovery=true`) instead of the
   * database, so a sitemap build costs the database nothing (W-57 P2). If the index is
   * not ready, or the first page is not an ok answer, the whole load is done once the
   * old way. Default false.
   */
  discovery?: boolean;
};

/** The in-memory index could not answer the first page; the caller may use the database path. */
export class DiscoveryUnavailableError extends Error {}

/**
 * Every open job, in pages (sitemap / legacy full dump only).
 * Interactive home uses `searchDiscoveryPage` (UX-11 PR 3) — do not call this from PublicSite.
 * Throws unless the result is complete: the search answers `ok` with no jobs when its database is unreachable.
 */
/** `AbortSignal.timeout` is missing before Safari 16 (iOS 15), where the browser loads the jobs itself. */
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

/** Backoff for attempt index 0..n after a retryable failure; caps at 4s; honours Retry-After seconds. */
export function retryDelayMs(attempt: number, retryAfterHeader: string | null): number {
  if (retryAfterHeader) {
    const sec = Number(retryAfterHeader);
    if (Number.isFinite(sec) && sec >= 0) return Math.min(Math.ceil(sec * 1000), 10_000);
  }
  return Math.min(250 * 2 ** attempt, 4_000);
}

function ingestItems(items: SearchItem[], seen: Set<string>, byId: Map<string, RawJob>): void {
  for (const item of items) {
    const id = text(item.id);
    if (id) seen.add(id);
    const job = toRawJob(item);
    if (job) byId.set(job.id, job);
  }
}

function assertSearchPage(body: SearchBody, page: number): { items: SearchItem[]; total: number } {
  const data = body.data;
  if (body.status !== 'ok' || !data || !Array.isArray(data.items)) throw new Error(`search returned no data on page ${page}`);
  if (data.source === 'none' || data.source === 'warming') {
    throw new Error(
      data.source === 'warming' ? 'search index warming' : 'search has no data source',
    );
  }
  if (typeof data.total !== 'number' || data.total <= 0) throw new Error('search reported no open jobs');
  return { items: data.items as SearchItem[], total: data.total };
}

async function fetchSearchPage(
  origin: string,
  page: number,
  signal: AbortSignal,
  fetchImpl: typeof fetch,
  maxRetries: number,
  sleepImpl: (ms: number, signal: AbortSignal) => Promise<void>,
  discovery = false,
): Promise<SearchBody> {
  let httpAttempt = 0;
  let warmingAttempt = 0;
  for (;;) {
    if (signal.aborted) {
      throw signal.reason instanceof Error ? signal.reason : new Error('aborted');
    }
    const query = `size=${PAGE_SIZE}&page=${page}&view=card${discovery ? '&discovery=true' : ''}`;
    const res = await fetchImpl(`${origin}/api/search/query?${query}`, {
      signal,
      headers: { accept: 'application/json' },
    });
    if (!res.ok) {
      const retryable = RETRYABLE_STATUSES.has(res.status);
      if (!retryable || httpAttempt >= maxRetries) {
        throw new Error(`search answered ${res.status} on page ${page}`);
      }
      await sleepImpl(retryDelayMs(httpAttempt, res.headers.get('retry-after')), signal);
      httpAttempt += 1;
      continue;
    }
    const body = (await res.json()) as SearchBody;
    // On the discovery path a warming index is reported at once; the caller falls back.
    if (body?.data?.source === 'warming' && !discovery) {
      if (warmingAttempt >= WARMING_MAX_ATTEMPTS) {
        throw new Error('search index warming');
      }
      await sleepImpl(WARMING_RETRY_DELAY_MS, signal);
      warmingAttempt += 1;
      continue;
    }
    return body;
  }
}

async function mapWithConcurrency<T, R>(items: T[], limit: number, fn: (item: T) => Promise<R>): Promise<R[]> {
  if (items.length === 0) return [];
  const results = new Array<R>(items.length);
  let next = 0;
  const worker = async () => {
    while (true) {
      const i = next;
      next += 1;
      if (i >= items.length) break;
      results[i] = await fn(items[i]);
    }
  };
  await Promise.all(Array.from({ length: Math.min(limit, items.length) }, worker));
  return results;
}

export async function loadOpenJobs(options: LoadOptions): Promise<RawJob[]> {
  if (!options.discovery) return loadAllPages(options, false);
  try {
    return await loadAllPages(options, true);
  } catch (error) {
    // The index is warming (a deploy) or answered with an error: read the database once.
    if (error instanceof DiscoveryUnavailableError) return loadAllPages(options, false);
    throw error;
  }
}

async function loadAllPages(
  {
    origin,
    timeoutMs,
    fetchImpl = fetch,
    concurrency,
    maxRetries = OPEN_JOBS_MAX_RETRIES,
    sleepImpl = defaultSleep,
  }: LoadOptions,
  discovery: boolean,
): Promise<RawJob[]> {
  const signal = timeoutSignal(timeoutMs);
  const byId = new Map<string, RawJob>();
  const seen = new Set<string>();
  const parallel = concurrency ?? openJobsParallelConcurrency();

  const firstBody = await fetchSearchPage(origin, 1, signal, fetchImpl, maxRetries, sleepImpl, discovery);
  if (
    discovery &&
    (firstBody?.status !== 'ok' ||
      firstBody.data?.source === 'warming' ||
      firstBody.data?.source === 'none')
  ) {
    throw new DiscoveryUnavailableError('discovery index unavailable');
  }
  const first = assertSearchPage(firstBody, 1);
  const total = first.total;
  ingestItems(first.items, seen, byId);

  const lastPage = Math.min(MAX_PAGES, Math.ceil(total / PAGE_SIZE));
  if (lastPage > 1) {
    const extraPages = Array.from({ length: lastPage - 1 }, (_, i) => i + 2);
    await mapWithConcurrency(extraPages, parallel, async (page) => {
      const body = await fetchSearchPage(origin, page, signal, fetchImpl, maxRetries, sleepImpl, discovery);
      const parsed = assertSearchPage(body, page);
      if (parsed.total !== total) throw new Error(`search total changed from ${total} to ${parsed.total} on page ${page}`);
      ingestItems(parsed.items, seen, byId);
    });
  }

  if (seen.size < total) throw new Error(`search returned ${seen.size} of ${total} open jobs`);
  return [...byId.values()];
}
