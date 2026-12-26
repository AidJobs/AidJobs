/**
 * UX-11 PR 3: page-sized PublicSite discovery search (in-memory index path).
 * Interactive home uses this instead of full-catalog loadOpenJobs.
 */

import type { RawJob } from './jobs';
import { edgeRateHeaders } from './edgeRateHeaders';
import {
  PAGE_SIZE,
  retryDelayMs,
  WARMING_MAX_ATTEMPTS,
  WARMING_RETRY_DELAY_MS,
} from './loadJobs';
import { catalogueNext, PAGE_REVALIDATE_S } from './catalogueCache';
import { toRawJob, type SearchCardItem } from './toRawJob';

/** Retry 503 (warming) only — never 429 (T6-04). */
const RETRYABLE_STATUSES = new Set([503]);

/** Interactive list page size (backend max 100; matches landings / SEO first-page cap). */
export const DISCOVERY_PAGE_SIZE = PAGE_SIZE;

export type DiscoverySort = 'recommended' | 'closing';

export type DiscoveryFacets = Record<string, Record<string, number>>;

export type DiscoveryFilters = {
  q?: string;
  orgs?: string[];
  countries?: string[];
  deadlines?: string[];
  sectors?: string[];
  contract?: string[];
  level?: string[];
  openTo?: string[];
  work?: string[];
  language?: string[];
  day?: string | null;
  /** `kind:key` strings for composer mentions. */
  mentions?: string[];
  sort?: DiscoverySort;
  /** Visitor calendar day YYYY-MM-DD for deadline buckets / recommended. */
  today?: string;
  facets?: boolean;
  facetSkip?: string[];
  includeOpenCount?: boolean;
  /** Force discovery path even for an otherwise legacy-shaped request. */
  discovery?: boolean;
};

export type DiscoveryPageResult = {
  items: RawJob[];
  total: number;
  page: number;
  size: number;
  source: string;
  facets: DiscoveryFacets;
  open_count: number | null;
  /**
   * When the backend answered (epoch ms, from its Date header), or null. Next's fetch cache keeps
   * the original headers, so a cached answer still reports its real age.
   */
  answered_at?: number | null;
};

type SearchBody = {
  status?: unknown;
  data?: {
    items?: unknown;
    total?: unknown;
    page?: unknown;
    size?: unknown;
    source?: unknown;
    facets?: unknown;
    open_count?: unknown;
  } | null;
  error?: unknown;
};

/** Combine caller abort with a wall-clock timeout (Safari 16+ has AbortSignal.timeout). */
function timeoutSignal(ms: number, external?: AbortSignal): AbortSignal {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(new Error('timed out')), ms);
  const onAbort = () => {
    clearTimeout(timer);
    if (!controller.signal.aborted) {
      controller.abort(external?.reason instanceof Error ? external.reason : new Error('aborted'));
    }
  };
  if (external) {
    if (external.aborted) onAbort();
    else external.addEventListener('abort', onAbort, { once: true });
  }
  controller.signal.addEventListener(
    'abort',
    () => {
      clearTimeout(timer);
      if (external) external.removeEventListener('abort', onAbort);
    },
    { once: true },
  );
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

function appendList(params: URLSearchParams, key: string, values: string[] | undefined) {
  if (!values?.length) return;
  for (const v of values) {
    if (v) params.append(key, v);
  }
}

/** Build `/api/search/query` URL for the PublicSite discovery path. */
export function buildDiscoveryQueryUrl(
  origin: string,
  filters: DiscoveryFilters,
  page: number,
  size: number = DISCOVERY_PAGE_SIZE,
): string {
  const params = new URLSearchParams();
  params.set('size', String(Math.max(1, Math.min(100, size))));
  params.set('page', String(Math.max(1, page)));
  params.set('view', 'card');
  // Always opt into the in-memory index for interactive / ISR seed (PR 3 cutover).
  params.set('discovery', 'true');
  const sort = filters.sort ?? 'recommended';
  params.set('sort', sort);
  if (filters.q?.trim()) params.set('q', filters.q.trim().slice(0, 200));
  appendList(params, 'org', filters.orgs);
  appendList(params, 'country', filters.countries);
  appendList(params, 'deadline', filters.deadlines);
  appendList(params, 'sector', filters.sectors);
  appendList(params, 'contract', filters.contract);
  appendList(params, 'level', filters.level);
  appendList(params, 'open_to', filters.openTo);
  appendList(params, 'work', filters.work);
  appendList(params, 'language', filters.language);
  appendList(params, 'mention', filters.mentions);
  if (filters.day) params.set('day', filters.day);
  if (filters.today) params.set('today', filters.today);
  if (filters.facets) params.set('facets', 'true');
  appendList(params, 'facet_skip', filters.facetSkip);
  if (filters.includeOpenCount) params.set('include_open_count', 'true');
  const base = origin.replace(/\/+$/, '');
  return `${base}/api/search/query?${params.toString()}`;
}

export type DiscoveryLoadOptions = {
  origin: string;
  timeoutMs: number;
  page?: number;
  size?: number;
  filters?: DiscoveryFilters;
  fetchImpl?: typeof fetch;
  signal?: AbortSignal;
  maxRetries?: number;
  sleepImpl?: (ms: number, signal: AbortSignal) => Promise<void>;
};

function parseFacets(raw: unknown): DiscoveryFacets {
  if (!raw || typeof raw !== 'object') return {};
  const out: DiscoveryFacets = {};
  for (const [dim, counts] of Object.entries(raw as Record<string, unknown>)) {
    if (!counts || typeof counts !== 'object') continue;
    const map: Record<string, number> = {};
    for (const [k, n] of Object.entries(counts as Record<string, unknown>)) {
      if (typeof n === 'number' && n > 0 && k) map[k] = n;
    }
    out[dim] = map;
  }
  return out;
}

/**
 * One discovery page (filters + recommended/closing + optional facets).
 * Throws on hard failures; callers keep prior seed on soft-revalidate errors.
 */
export async function searchDiscoveryPage({
  origin,
  timeoutMs,
  page = 1,
  size = DISCOVERY_PAGE_SIZE,
  filters = {},
  fetchImpl = fetch,
  signal: externalSignal,
  maxRetries = 3,
  sleepImpl = defaultSleep,
}: DiscoveryLoadOptions): Promise<DiscoveryPageResult> {
  const signal = timeoutSignal(timeoutMs, externalSignal);
  const url = buildDiscoveryQueryUrl(origin, { discovery: true, ...filters }, page, size);

  let body: SearchBody | null = null;
  let answeredAt: number | null = null;
  let httpAttempt = 0;
  let warmingAttempt = 0;
  for (;;) {
    if (signal.aborted) {
      throw signal.reason instanceof Error ? signal.reason : new Error('aborted');
    }
    const serverIsr = fetchImpl === fetch && typeof window === 'undefined';
    const init: RequestInit & { next?: { revalidate: number; tags: string[] } } = {
      signal,
      headers: await edgeRateHeaders(
        { accept: 'application/json' },
        serverIsr ? { omitClientIp: true } : undefined,
      ),
    };
    // Server ISR fetches share the catalogue tag; the browser list stays live and untagged.
    if (serverIsr) {
      init.next = catalogueNext(PAGE_REVALIDATE_S);
    }
    const res = await fetchImpl(url, init);
    if (!res.ok) {
      const retryable = RETRYABLE_STATUSES.has(res.status);
      if (!retryable || httpAttempt >= maxRetries) {
        throw new Error(`search answered ${res.status}`);
      }
      await sleepImpl(retryDelayMs(httpAttempt, res.headers.get('retry-after')), signal);
      httpAttempt += 1;
      continue;
    }
    body = (await res.json()) as SearchBody;
    answeredAt = answeredAtFrom(res.headers?.get('date') ?? null);
    if (!body || body.status !== 'ok' || !body.data || !Array.isArray(body.data.items)) {
      throw new Error('search returned no data');
    }
    // Permanent empty index — do not wait.
    if (body.data.source === 'none') {
      throw new Error('search has no data source');
    }
    // Cold Render: index rebuild in progress — poll same URL until ready or budget ends.
    if (body.data.source === 'warming') {
      if (warmingAttempt >= WARMING_MAX_ATTEMPTS) {
        throw new Error('search index warming');
      }
      await sleepImpl(WARMING_RETRY_DELAY_MS, signal);
      warmingAttempt += 1;
      continue;
    }
    break;
  }

  if (!body || body.status !== 'ok' || !body.data || !Array.isArray(body.data.items)) {
    throw new Error('search returned no data');
  }
  const total = typeof body.data.total === 'number' ? body.data.total : 0;
  const items: RawJob[] = [];
  for (const raw of body.data.items as SearchCardItem[]) {
    const job = toRawJob(raw);
    if (job) items.push(job);
  }
  const openCount =
    typeof body.data.open_count === 'number' ? body.data.open_count : null;

  return {
    items,
    total,
    page: typeof body.data.page === 'number' ? body.data.page : page,
    size: typeof body.data.size === 'number' ? body.data.size : size,
    source: typeof body.data.source === 'string' ? body.data.source : 'index',
    facets: parseFacets(body.data.facets),
    open_count: openCount,
    answered_at: answeredAt,
  };
}

function answeredAtFrom(date: string | null): number | null {
  if (!date) return null;
  const ms = Date.parse(date);
  return Number.isFinite(ms) ? ms : null;
}

/** YYYY-MM-DD for the visitor's local calendar (deadline buckets). */
export function localTodayIso(nowMs: number = Date.now()): string {
  const d = new Date(nowMs);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

/** Serialize composer mentions for the discovery `mention` query param. */
export function mentionsToQueryParams(
  mentions: Array<{ kind: string; key: string }>,
): string[] {
  const out: string[] = [];
  for (const m of mentions) {
    if (!m.kind || !m.key) continue;
    out.push(`${m.kind}:${m.key}`);
  }
  return out;
}
