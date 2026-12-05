import type { RawJob } from './jobs';
import { EMPTY_FACTS, parseFacts } from './facts';

/** The backend's page-size limit for `/api/search/query`. */
export const PAGE_SIZE = 100;
const MAX_PAGES = 50;

/** Parallel fetches for pages 2+ while page 1 runs alone for `total`. */
export const OPEN_JOBS_PARALLEL_CONCURRENCY = 6;

/** Default server timeout for all pages together (under Vercel `maxDuration` 60s). */
export const OPEN_JOBS_TIMEOUT_MS = 55_000;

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

export type LoadOptions = {
  /** Backend origin on the server; '' in the browser, which goes through the site's `/api/search` rewrite. */
  origin: string;
  /** Time allowed for all pages together. */
  timeoutMs: number;
  fetchImpl?: typeof fetch;
};

/**
 * Every open job, in pages. Throws unless the result is complete: the search answers `ok` with no jobs when its
 * database is unreachable, and its order is not unique, so a short or repeated page would otherwise pass as real.
 */
/** `AbortSignal.timeout` is missing before Safari 16 (iOS 15), where the browser loads the jobs itself. */
function timeoutSignal(ms: number): AbortSignal {
  if (typeof AbortSignal.timeout === 'function') return AbortSignal.timeout(ms);
  const controller = new AbortController();
  setTimeout(() => controller.abort(new Error('timed out')), ms);
  return controller.signal;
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
  if (data.source === 'none') throw new Error('search has no data source');
  if (typeof data.total !== 'number' || data.total <= 0) throw new Error('search reported no open jobs');
  return { items: data.items as SearchItem[], total: data.total };
}

async function fetchSearchPage(
  origin: string,
  page: number,
  signal: AbortSignal,
  fetchImpl: typeof fetch,
): Promise<SearchBody> {
  const res = await fetchImpl(
    `${origin}/api/search/query?size=${PAGE_SIZE}&page=${page}&view=card`,
    {
    signal,
      headers: { accept: 'application/json' },
    },
  );
  if (!res.ok) throw new Error(`search answered ${res.status} on page ${page}`);
  return (await res.json()) as SearchBody;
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

export async function loadOpenJobs({ origin, timeoutMs, fetchImpl = fetch }: LoadOptions): Promise<RawJob[]> {
  const signal = timeoutSignal(timeoutMs);
  const byId = new Map<string, RawJob>();
  const seen = new Set<string>();

  const firstBody = await fetchSearchPage(origin, 1, signal, fetchImpl);
  const first = assertSearchPage(firstBody, 1);
  const total = first.total;
  ingestItems(first.items, seen, byId);

  const lastPage = Math.min(MAX_PAGES, Math.ceil(total / PAGE_SIZE));
  if (lastPage > 1) {
    const extraPages = Array.from({ length: lastPage - 1 }, (_, i) => i + 2);
    await mapWithConcurrency(extraPages, OPEN_JOBS_PARALLEL_CONCURRENCY, async (page) => {
      const body = await fetchSearchPage(origin, page, signal, fetchImpl);
      const parsed = assertSearchPage(body, page);
      if (parsed.total !== total) throw new Error(`search total changed from ${total} to ${parsed.total} on page ${page}`);
      ingestItems(parsed.items, seen, byId);
    });
  }

  if (seen.size < total) throw new Error(`search returned ${seen.size} of ${total} open jobs`);
  return [...byId.values()];
}