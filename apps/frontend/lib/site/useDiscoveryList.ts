/**
 * UX-11 PR 3: fetch + merge discovery pages for PublicSite.
 * Keeps a known-by-id map for Saved / job detail without a full catalog dump.
 * Closing panel: day histogram via facets.day; jobs loaded for the selected day only.
 * Closing meta/day requests inherit the active discovery filters (composer + pills).
 */

'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { CatalogEntry } from './composerSuggest';
import { catalogFromFacets } from './composerSuggest';
import {
  soonDayGroupsFromFacets,
  type ClosingDayGroup,
} from './closingDays';
import {
  DISCOVERY_PAGE_SIZE,
  localTodayIso,
  mentionsToQueryParams,
  searchDiscoveryPage,
  type DiscoveryFacets,
  type DiscoveryFilters,
  type DiscoverySort,
} from './discoverySearch';
import {
  canLoadMore,
  canRestoreInitialSeed,
  isClosingPending,
  listIsStale,
  seedIsFresh,
} from './discoveryListState';
import { readInitialJobsFromDom, type InitialJobsSeed } from './initialJobsSeed';
import type { RawJob } from './jobs';
import { scheduleIdle } from './scheduleIdle';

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

function isUnfiltered(q: DiscoveryListQuery): boolean {
  return (
    !q.q &&
    q.orgs.length === 0 &&
    q.countries.length === 0 &&
    q.deadlines.length === 0 &&
    q.sectors.length === 0 &&
    q.contract.length === 0 &&
    q.level.length === 0 &&
    q.openTo.length === 0 &&
    q.work.length === 0 &&
    q.language.length === 0 &&
    !q.day &&
    q.mentions.length === 0
  );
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

/** Closing soon within the current composer/pill filter context. */
function toClosingFilters(
  q: DiscoveryListQuery,
  today: string,
  day: string | null,
  withFacets: boolean,
): DiscoveryFilters {
  return {
    discovery: true,
    sort: 'closing',
    q: q.q || undefined,
    orgs: q.orgs,
    countries: q.countries,
    deadlines: ['soon'],
    sectors: q.sectors,
    contract: q.contract,
    level: q.level,
    openTo: q.openTo,
    work: q.work,
    language: q.language,
    day: day || undefined,
    mentions: mentionsToQueryParams(q.mentions),
    today,
    facets: withFacets,
    includeOpenCount: false,
  };
}

function mergeKnown(prev: Map<string, RawJob>, items: RawJob[]): Map<string, RawJob> {
  if (items.length === 0) return prev;
  const next = new Map(prev);
  for (const j of items) next.set(j.id, j);
  return next;
}

function readSeed(
  hasInitialJobs: boolean,
  initialSeed?: InitialJobsSeed | null,
): InitialJobsSeed | null {
  if (initialSeed?.jobs) return initialSeed;
  if (!hasInitialJobs || typeof window === 'undefined') return null;
  return readInitialJobsFromDom();
}

function orgCountFromFacets(facets: DiscoveryFacets | undefined | null): number {
  if (!facets?.org) return 0;
  return Object.keys(facets.org).length;
}

export type DiscoveryListState = {
  listJobs: RawJob[];
  knownById: Map<string, RawJob>;
  matchTotal: number;
  openCount: number | null;
  /** Unfiltered organisation count for the header (not skip-aware facets). */
  orgCatalogCount: number;
  facets: DiscoveryFacets;
  catalog: CatalogEntry[];
  /** Jobs for the selected Closing day (not the full soon set). */
  closingJobs: RawJob[];
  closingDayGroups: ClosingDayGroup[];
  closingSelectedDay: string | null;
  closingTotal: number;
  /** True after Closing meta for the current query has arrived. */
  closingMetaReady: boolean;
  /** True after Closing meta has arrived for any query (including a previous one). */
  closingEverSettled: boolean;
  /** Closing numbers and aside still belong to a previous query (not yet replaced or failed). */
  closingPending: boolean;
  closingDayLoading: boolean;
  setClosingSelectedDay: (date: string | null) => void;
  load: 'ready' | 'loading' | 'failed';
  /** Held rows answer a different query than the current one (replacement search in flight). */
  listStale: boolean;
  /** True until the first interactive ready — SEO island only then. */
  showSeoIsland: boolean;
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
  initialSeed?: InitialJobsSeed | null;
  query: DiscoveryListQuery;
  todayMs: number;
}): DiscoveryListState {
  const { hasInitialJobs, bootPending, initialOpenCount, initialSeed = null, query, todayMs } = opts;

  const seed = useMemo(
    () => readSeed(hasInitialJobs, initialSeed),
    [hasInitialJobs, initialSeed],
  );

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
  const [orgCatalogCount, setOrgCatalogCount] = useState(() => orgCountFromFacets(seed?.facets));
  const [facets, setFacets] = useState<DiscoveryFacets>(() => seed?.facets ?? {});
  const [catalog, setCatalog] = useState<CatalogEntry[]>(() =>
    seed?.facets ? catalogFromFacets(seed.facets) : [],
  );
  const [closingJobs, setClosingJobs] = useState<RawJob[]>([]);
  const [closingDayGroups, setClosingDayGroups] = useState<ClosingDayGroup[]>([]);
  const [closingSelectedDay, setClosingSelectedDayState] = useState<string | null>(null);
  const [closingTotal, setClosingTotal] = useState(0);
  const [closingMetaKey, setClosingMetaKey] = useState<string | null>(null);
  const [closingMetaFailedKey, setClosingMetaFailedKey] = useState<string | null>(null);
  const [closingDayLoading, setClosingDayLoading] = useState(false);
  // Server render uses the passed seed so the first HTML includes JobRow /jobs/… links.
  // Never mark ready on hasInitialJobs alone — that shipped "No jobs match" with an empty list.
  const [load, setLoad] = useState<'ready' | 'loading' | 'failed'>(() =>
    seed?.jobs.length ? 'ready' : 'loading',
  );
  const [showSeoIsland, setShowSeoIsland] = useState(() => !(seed?.jobs.length));
  const [loadingMore, setLoadingMore] = useState(false);
  const [page, setPage] = useState(1);
  const keyRef = useRef<string | null>(null);
  /** Mount query key: the homepage seed (unfiltered) answers it. */
  const mountKeyRef = useRef(queryKey(query));
  /** Key of the query the held rows answer; null when no rows are held. */
  const [listKey, setListKey] = useState<string | null>(() =>
    seed?.jobs.length ? queryKey(query) : null,
  );
  const listKeyRef = useRef<string | null>(seed?.jobs.length ? queryKey(query) : null);
  const abortRef = useRef<AbortController | null>(null);
  const closingMetaAbort = useRef<AbortController | null>(null);
  const closingDayAbort = useRef<AbortController | null>(null);
  const catalogAbort = useRef<AbortController | null>(null);
  const hasItemsRef = useRef((seed?.jobs.length ?? 0) > 0);
  /** Once the first seed is applied or the first fetch settles, an empty list stays empty. */
  const seedSettledRef = useRef((seed?.jobs.length ?? 0) > 0);
  const closingDayRef = useRef<string | null>(null);
  const fetchGenRef = useRef(0);
  /** The mount seed only; a late DOM seed keeps the first-paint refresh. */
  const mountSeedRef = useRef(seed?.jobs.length ? seed : null);

  // Seed may appear after first paint (script after PublicSite). Do not refill a
  // later empty search or a failed search with that homepage seed.
  useEffect(() => {
    if (
      !canRestoreInitialSeed({
        hasInitialJobs,
        listLength: listJobs.length,
        seedSettled: seedSettledRef.current,
        load,
      })
    ) {
      return;
    }
    const late = readInitialJobsFromDom();
    if (!late?.jobs.length) return;
    seedSettledRef.current = true;
    setListJobs(late.jobs);
    setKnownById((prev) => mergeKnown(prev, late.jobs));
    setMatchTotal(late.total);
    if (late.open_count != null) setOpenCount(late.open_count);
    if (late.facets && Object.keys(late.facets).length) {
      setFacets(late.facets);
      setCatalog(catalogFromFacets(late.facets));
      const n = orgCountFromFacets(late.facets);
      if (n > 0) setOrgCatalogCount(n);
    }
    hasItemsRef.current = true;
    // Ref only: a late seed answers the mount query; the first settle sets the key state.
    listKeyRef.current = mountKeyRef.current;
    setLoad('ready');
    setShowSeoIsland(false);
  }, [hasInitialJobs, listJobs.length, load]);

  const today = localTodayIso(todayMs);

  const runFetch = useCallback(
    async (pageNum: number, mode: 'replace' | 'append' | 'soft', forKey: string) => {
      if (query.savedOnly) return;
      abortRef.current?.abort();
      const ac = new AbortController();
      abortRef.current = ac;
      const gen = ++fetchGenRef.current;
      if (mode === 'replace') {
        setLoad('loading');
        // Keep ISR seed / prior rows while the index may still be warming (retry in searchDiscoveryPage).
        // Clear only when we have nothing to show, or after a definitive failure below.
        if (!hasItemsRef.current) {
          setListJobs([]);
          setMatchTotal(0);
          listKeyRef.current = null;
          setListKey(null);
        }
      }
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
        if (ac.signal.aborted || gen !== fetchGenRef.current || keyRef.current !== forKey) return;
        // Never append a page of one query onto rows that answer another.
        if (mode === 'append' && listKeyRef.current !== forKey) return;
        seedSettledRef.current = true;
        setMatchTotal(result.total);
        if (result.open_count != null) setOpenCount(result.open_count);
        if (Object.keys(result.facets).length) {
          setFacets(result.facets);
          // Composer @ catalog stays the unfiltered open-set catalogue (UX-32 behaviour).
          if (isUnfiltered(query) && (result.facets.org || result.facets.role || result.facets.hub)) {
            setCatalog(catalogFromFacets(result.facets));
            const n = orgCountFromFacets(result.facets);
            if (n > 0) setOrgCatalogCount(n);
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
          listKeyRef.current = forKey;
          setListKey(forKey);
        }
        setPage(pageNum);
        setLoad('ready');
        setShowSeoIsland(false);
      } catch {
        if (ac.signal.aborted || gen !== fetchGenRef.current) return;
        if (mode === 'soft') return;
        // New-query failures must not keep a prior list as if it matched.
        seedSettledRef.current = true;
        setListJobs([]);
        setMatchTotal(0);
        hasItemsRef.current = false;
        listKeyRef.current = null;
        setListKey(null);
        setLoad('failed');
        setShowSeoIsland(false);
      } finally {
        if (!ac.signal.aborted && gen === fetchGenRef.current) setLoadingMore(false);
      }
    },
    [query, today],
  );

  /** Unfiltered composer catalogue only (no list, no counts); the embedded seed omits title words. */
  const loadCatalogue = useCallback(() => {
    catalogAbort.current?.abort();
    const ac = new AbortController();
    catalogAbort.current = ac;
    searchDiscoveryPage({
      origin: '',
      timeoutMs: 60_000,
      page: 1,
      size: 1,
      filters: {
        discovery: true,
        sort: 'recommended',
        today,
        facets: true,
        includeOpenCount: true,
      },
      signal: ac.signal,
    })
      .then((result) => {
        if (ac.signal.aborted || !Object.keys(result.facets).length) return;
        setCatalog(catalogFromFacets(result.facets));
        const n = orgCountFromFacets(result.facets);
        if (n > 0) setOrgCatalogCount(n);
      })
      .catch(() => undefined);
  }, [today]);

  useEffect(() => {
    if (bootPending) return;
    if (query.savedOnly) {
      abortRef.current?.abort();
      setLoad('ready');
      setShowSeoIsland(false);
      return;
    }
    const key = queryKey(query);
    if (keyRef.current === key) return;
    const first = keyRef.current === null;
    keyRef.current = key;
    // First paint after boot: soft-revalidate one page when we already have an ISR seed.
    // Defer to idle so hydrate / first JobRows aren't competing with the network+merge (TBT).
    if (first && hasItemsRef.current) {
      // W-1: a seed under SEED_FRESH_MS old already answers the unfiltered mount query.
      const mountSeed = mountSeedRef.current;
      const fresh = mountSeed !== null && isUnfiltered(query) && seedIsFresh(mountSeed.generated_at, Date.now());
      if (fresh && mountSeed.facets.title) return;
      const cancelIdle = scheduleIdle(() => (fresh ? loadCatalogue() : void runFetch(1, 'soft', key)), {
        timeout: 2500,
        fallbackMs: 400,
      });
      return () => {
        cancelIdle();
      };
    }
    void runFetch(1, 'replace', key);
  }, [bootPending, query, runFetch, loadCatalogue]);

  // Keep an unfiltered @ catalogue even if the user filters during boot (own abort).
  useEffect(() => {
    if (bootPending || query.savedOnly) return;
    if (isUnfiltered(query)) return;
    if (catalog.length > 0 && orgCatalogCount > 0) return;
    catalogAbort.current?.abort();
    const ac = new AbortController();
    catalogAbort.current = ac;
    searchDiscoveryPage({
      origin: '',
      timeoutMs: 60_000,
      page: 1,
      size: 1,
      filters: {
        discovery: true,
        sort: 'recommended',
        today,
        facets: true,
        includeOpenCount: true,
      },
      signal: ac.signal,
    })
      .then((result) => {
        if (ac.signal.aborted) return;
        if (Object.keys(result.facets).length) {
          setCatalog(catalogFromFacets(result.facets));
          const n = orgCountFromFacets(result.facets);
          if (n > 0) setOrgCatalogCount(n);
        }
        if (result.open_count != null) setOpenCount(result.open_count);
      })
      .catch(() => undefined);
    return () => ac.abort();
  }, [bootPending, query, today, catalog.length, orgCatalogCount]);

  const fetchClosingDayJobs = useCallback(
    async (date: string, signal: AbortSignal, q: DiscoveryListQuery) => {
      setClosingDayLoading(true);
      try {
        const result = await searchDiscoveryPage({
          origin: '',
          timeoutMs: 60_000,
          page: 1,
          size: DISCOVERY_PAGE_SIZE,
          filters: toClosingFilters(q, today, date, false),
          signal,
        });
        if (signal.aborted) return;
        setClosingJobs(result.items);
        setKnownById((prev) => mergeKnown(prev, result.items));
      } catch {
        if (signal.aborted) return;
        setClosingJobs([]);
      } finally {
        if (!signal.aborted) setClosingDayLoading(false);
      }
    },
    [today],
  );

  // Closing meta: soon histogram within the active discovery filters.
  useEffect(() => {
    if (bootPending) return;
    if (query.savedOnly) {
      // Abort in-flight Closing fetches; expose empty Closing via the return below
      // (avoid sync setState here — keeps the react-hooks/set-state-in-effect budget).
      closingMetaAbort.current?.abort();
      closingDayAbort.current?.abort();
      return;
    }
    closingMetaAbort.current?.abort();
    const ac = new AbortController();
    closingMetaAbort.current = ac;
    let cancelled = false;
    const metaKey = queryKey(query);
    searchDiscoveryPage({
      origin: '',
      timeoutMs: 60_000,
      page: 1,
      size: 1,
      filters: toClosingFilters(query, today, null, true),
      signal: ac.signal,
    })
      .then((result) => {
        if (cancelled || ac.signal.aborted) return;
        const groups = soonDayGroupsFromFacets(result.facets.day, today);
        setClosingDayGroups(groups);
        setClosingTotal(
          typeof result.facets.deadline?.soon === 'number'
            ? result.facets.deadline.soon
            : result.total,
        );
        setClosingMetaKey(metaKey);
        setClosingMetaFailedKey(null);
        const nextDay = groups[0]?.date ?? null;
        closingDayRef.current = nextDay;
        setClosingSelectedDayState(nextDay);
        if (nextDay) {
          closingDayAbort.current?.abort();
          const dayAc = new AbortController();
          closingDayAbort.current = dayAc;
          void fetchClosingDayJobs(nextDay, dayAc.signal, query);
        } else {
          setClosingJobs([]);
        }
      })
      .catch(() => {
        if (cancelled || ac.signal.aborted) return;
        setClosingMetaFailedKey(metaKey);
      });
    return () => {
      cancelled = true;
      ac.abort();
    };
  }, [bootPending, today, fetchClosingDayJobs, query]);

  const setClosingSelectedDay = useCallback(
    (date: string | null) => {
      const next = date;
      if (next === closingDayRef.current) return;
      closingDayRef.current = next;
      setClosingSelectedDayState(next);
      closingDayAbort.current?.abort();
      if (!next) {
        setClosingJobs([]);
        return;
      }
      const ac = new AbortController();
      closingDayAbort.current = ac;
      void fetchClosingDayJobs(next, ac.signal, query);
    },
    [fetchClosingDayJobs, query],
  );

  const refresh = useCallback(() => {
    const key = keyRef.current ?? queryKey(query);
    void runFetch(1, 'replace', key);
  }, [runFetch, query]);

  const currentKey = useMemo(() => queryKey(query), [query]);
  const listStale = listIsStale({ listKey, queryKey: currentKey, savedOnly: query.savedOnly, load });
  const hasMore = canLoadMore({
    savedOnly: query.savedOnly,
    loadingMore,
    load,
    listStale,
    listLength: listJobs.length,
    matchTotal,
  });
  // Button visibility stays on hasMore below; this guards the call itself.
  const loadMore = useCallback(() => {
    if (!hasMore) return;
    const key = keyRef.current ?? currentKey;
    void runFetch(page + 1, 'append', key);
  }, [hasMore, currentKey, page, runFetch]);

  const rememberJob = useCallback((job: RawJob) => {
    setKnownById((prev) => mergeKnown(prev, [job]));
  }, []);

  return {
    listJobs,
    knownById,
    matchTotal,
    openCount,
    orgCatalogCount,
    facets,
    catalog,
    closingJobs: query.savedOnly ? [] : closingJobs,
    closingDayGroups: query.savedOnly ? [] : closingDayGroups,
    closingSelectedDay: query.savedOnly ? null : closingSelectedDay,
    closingTotal: query.savedOnly ? 0 : closingTotal,
    closingMetaReady: query.savedOnly ? true : closingMetaKey === currentKey,
    closingEverSettled: query.savedOnly ? true : closingMetaKey !== null,
    closingPending: isClosingPending({
      savedOnly: query.savedOnly,
      closingEverSettled: closingMetaKey !== null,
      closingMetaReady: closingMetaKey === currentKey,
      closingMetaFailed: closingMetaFailedKey === currentKey,
    }),
    closingDayLoading: query.savedOnly ? false : closingDayLoading,
    setClosingSelectedDay,
    load,
    listStale,
    showSeoIsland,
    loadingMore,
    hasMore,
    refresh,
    loadMore,
    rememberJob,
  };
}
