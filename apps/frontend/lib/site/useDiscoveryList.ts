/**
 * UX-11 PR 3: fetch + merge discovery pages for PublicSite.
 * Keeps a known-by-id map for Saved / job detail without a full catalog dump.
 */

'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { CatalogEntry } from './composerSuggest';
import { catalogFromFacets } from './composerSuggest';
import {
  DISCOVERY_PAGE_SIZE,
  localTodayIso,
  mentionsToQueryParams,
  searchDiscoveryPage,
  type DiscoveryFacets,
  type DiscoveryFilters,
  type DiscoverySort,
} from './discoverySearch';
import { readInitialJobsFromDom, type InitialJobsSeed } from './initialJobsSeed';
import type { RawJob } from './jobs';

export type DiscoveryListQuery = {
  sort: DiscoverySort;
  q: string;
  orgs: string[];
  countries: string[];
  deadlines: string[];
  sectors: string[];
  contract: string[];
  level: string[];
  openTo: string[];
  work: string[];
  language: string[];
  day: string | null;
  mentions: Array<{ kind: string; key: string }>;
  /** When true, skip server fetch (Saved is device-local over known ids). */
  savedOnly: boolean;
};

function queryKey(q: DiscoveryListQuery): string {
  return JSON.stringify(q);
}

function toFilters(q: DiscoveryListQuery, today: string): DiscoveryFilters {
  return {
    discovery: true,
    sort: q.sort,
    q: q.q || undefined,
    orgs: q.orgs,
    countries: q.countries,
    deadlines: q.deadlines,
    sectors: q.sectors,
    contract: q.contract,
    level: q.level,
    openTo: q.openTo,
    work: q.work,
    language: q.language,
    day: q.day,
    mentions: mentionsToQueryParams(q.mentions),
    today,
    facets: true,
    includeOpenCount: true,
  };
}

function mergeKnown(prev: Map<string, RawJob>, items: RawJob[]): Map<string, RawJob> {
  if (items.length === 0) return prev;
  const next = new Map(prev);
  for (const j of items) next.set(j.id, j);
  return next;
}

function readSeed(hasInitialJobs: boolean): InitialJobsSeed | null {
  if (!hasInitialJobs || typeof window === 'undefined') return null;
  return readInitialJobsFromDom();
}

export type DiscoveryListState = {
  listJobs: RawJob[];
  knownById: Map<string, RawJob>;
  matchTotal: number;
  openCount: number | null;
  facets: DiscoveryFacets;
  catalog: CatalogEntry[];
  closingJobs: RawJob[];
  load: 'ready' | 'loading' | 'failed';
  loadingMore: boolean;
  hasMore: boolean;
  refresh: () => void;
  loadMore: () => void;
  /** Merge a card into knownById (deep link / public job fetch). */
  rememberJob: (job: RawJob) => void;
};

export function useDiscoveryList(opts: {
  hasInitialJobs: boolean;
  bootPending: boolean;
  initialOpenCount: number | null;
  query: DiscoveryListQuery;
  todayMs: number;
}): DiscoveryListState {
  const { hasInitialJobs, bootPending, initialOpenCount, query, todayMs } = opts;

  const seed = useMemo(() => readSeed(hasInitialJobs), [hasInitialJobs]);

  const [listJobs, setListJobs] = useState<RawJob[]>(() => seed?.jobs ?? []);
  const [knownById, setKnownById] = useState<Map<string, RawJob>>(() => {
    const m = new Map<string, RawJob>();
    for (const j of seed?.jobs ?? []) m.set(j.id, j);
    return m;
  });
  const [matchTotal, setMatchTotal] = useState(() => seed?.total ?? 0);
  const [openCount, setOpenCount] = useState<number | null>(
    () => seed?.open_count ?? initialOpenCount,
  );
  const [facets, setFacets] = useState<DiscoveryFacets>(() => seed?.facets ?? {});
  const [catalog, setCatalog] = useState<CatalogEntry[]>(() =>
    seed?.facets ? catalogFromFacets(seed.facets) : [],
  );
  const [closingJobs, setClosingJobs] = useState<RawJob[]>([]);
  const [load, setLoad] = useState<'ready' | 'loading' | 'failed'>(() =>
    seed?.jobs.length || hasInitialJobs ? 'ready' : 'loading',
  );
  const [loadingMore, setLoadingMore] = useState(false);
  const [page, setPage] = useState(1);
  const keyRef = useRef<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const hasItemsRef = useRef((seed?.jobs.length ?? 0) > 0);

  // useLayoutEffect path: seed may appear after first paint (script after PublicSite).
  useEffect(() => {
    if (!hasInitialJobs || listJobs.length) return;
    const late = readInitialJobsFromDom();
    if (!late?.jobs.length) return;
    setListJobs(late.jobs);
    setKnownById((prev) => mergeKnown(prev, late.jobs));
    setMatchTotal(late.total);
    if (late.open_count != null) setOpenCount(late.open_count);
    if (late.facets && Object.keys(late.facets).length) {
      setFacets(late.facets);
      setCatalog(catalogFromFacets(late.facets));
    }
    hasItemsRef.current = true;
    setLoad('ready');
  }, [hasInitialJobs, listJobs.length]);

  const today = localTodayIso(todayMs);

  const runFetch = useCallback(
    async (pageNum: number, mode: 'replace' | 'append' | 'soft') => {
      if (query.savedOnly) return;
      abortRef.current?.abort();
      const ac = new AbortController();
      abortRef.current = ac;
      if (mode === 'replace' && !hasItemsRef.current) setLoad('loading');
      if (mode === 'append') setLoadingMore(true);
      try {
        const result = await searchDiscoveryPage({
          origin: '',
          timeoutMs: 60_000,
          page: pageNum,
          size: DISCOVERY_PAGE_SIZE,
          filters: toFilters(query, today),
          signal: ac.signal,
        });
        if (ac.signal.aborted) return;
        setMatchTotal(result.total);
        if (result.open_count != null) setOpenCount(result.open_count);
        if (Object.keys(result.facets).length) {
          setFacets(result.facets);
          // Composer @ catalog stays the unfiltered open-set catalogue (UX-32 behaviour).
          const unfiltered =
            !query.q &&
            query.orgs.length === 0 &&
            query.countries.length === 0 &&
            query.deadlines.length === 0 &&
            query.sectors.length === 0 &&
            query.contract.length === 0 &&
            query.level.length === 0 &&
            query.openTo.length === 0 &&
            query.work.length === 0 &&
            query.language.length === 0 &&
            !query.day &&
            query.mentions.length === 0;
          if (unfiltered && (result.facets.org || result.facets.role || result.facets.hub)) {
            setCatalog(catalogFromFacets(result.facets));
          }
        }
        setKnownById((prev) => mergeKnown(prev, result.items));
        if (mode === 'append') {
          setListJobs((prev) => {
            const seen = new Set(prev.map((j) => j.id));
            const merged = [...prev, ...result.items.filter((j) => !seen.has(j.id))];
            hasItemsRef.current = merged.length > 0;
            return merged;
          });
        } else {
          setListJobs(result.items);
          hasItemsRef.current = result.items.length > 0;
        }
        setPage(pageNum);
        setLoad('ready');
      } catch {
        if (ac.signal.aborted) return;
        if (mode === 'soft') return;
        setLoad(hasItemsRef.current ? 'ready' : 'failed');
      } finally {
        if (!ac.signal.aborted) setLoadingMore(false);
      }
    },
    [query, today],
  );

  useEffect(() => {
    if (bootPending) return;
    if (query.savedOnly) {
      setLoad('ready');
      return;
    }
    const key = queryKey(query);
    if (keyRef.current === key) return;
    const first = keyRef.current === null;
    keyRef.current = key;
    // First paint after boot: soft-revalidate one page when we already have an ISR seed.
    if (first && hasItemsRef.current) {
      void runFetch(1, 'soft');
      return;
    }
    void runFetch(1, 'replace');
  }, [bootPending, query, runFetch]);

  useEffect(() => {
    if (bootPending) return;
    let cancelled = false;
    searchDiscoveryPage({
      origin: '',
      timeoutMs: 60_000,
      page: 1,
      size: DISCOVERY_PAGE_SIZE,
      filters: {
        discovery: true,
        sort: 'closing',
        deadlines: ['soon'],
        today,
        facets: false,
      },
    })
      .then((result) => {
        if (cancelled) return;
        setClosingJobs(result.items);
        setKnownById((prev) => mergeKnown(prev, result.items));
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [bootPending, today]);

  const refresh = useCallback(() => {
    void runFetch(1, 'replace');
  }, [runFetch]);

  const loadMore = useCallback(() => {
    if (loadingMore || query.savedOnly) return;
    if (listJobs.length >= matchTotal) return;
    void runFetch(page + 1, 'append');
  }, [loadingMore, query.savedOnly, listJobs.length, matchTotal, page, runFetch]);

  const rememberJob = useCallback((job: RawJob) => {
    setKnownById((prev) => mergeKnown(prev, [job]));
  }, []);

  const hasMore = !query.savedOnly && listJobs.length < matchTotal;

  return {
    listJobs,
    knownById,
    matchTotal,
    openCount,
    facets,
    catalog,
    closingJobs,
    load,
    loadingMore,
    hasMore,
    refresh,
    loadMore,
    rememberJob,
  };
}
