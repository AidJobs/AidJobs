/**
 * Discovery list rules that must stay true after the homepage seed has hydrated.
 * The seed may fill an empty list only before the first interactive settle.
 */

export function canRestoreInitialSeed(opts: {
  hasInitialJobs: boolean;
  listLength: number;
  seedSettled: boolean;
  load: 'ready' | 'loading' | 'failed';
}): boolean {
  if (!opts.hasInitialJobs || opts.seedSettled || opts.listLength > 0) return false;
  if (opts.load === 'failed') return false;
  return true;
}

/** W-1: a homepage seed younger than this skips the first-paint list refresh. */
export const SEED_FRESH_MS = 10 * 60 * 1000;

/** Visitor and server clocks differ; a seed dated further ahead than this counts as unknown. */
export const SEED_CLOCK_SKEW_MS = 60 * 1000;

/**
 * True when the seed's answer time is known, under SEED_FRESH_MS old, and on the visitor's day.
 * The seed answers for the server's UTC day, while the browser asks for the visitor's local day
 * (`visitorToday`, YYYY-MM-DD); on any other day its open set and counts differ. The age is read on
 * the visitor's clock, so a wrong clock can only skip a refresh within that same day.
 */
export function seedIsFresh(
  generatedAt: number | null | undefined,
  nowMs: number,
  visitorToday: string,
): boolean {
  if (typeof generatedAt !== 'number' || !Number.isFinite(generatedAt)) return false;
  if (new Date(generatedAt).toISOString().slice(0, 10) !== visitorToday) return false;
  const age = nowMs - generatedAt;
  return age >= -SEED_CLOCK_SKEW_MS && age < SEED_FRESH_MS;
}

/** Closing pill count. After this query's soon count has arrived, zero stays zero. */
export function closingCountForDisplay(opts: {
  closingTotal: number;
  closingMetaReady: boolean;
  facetSoon: number | undefined;
  closingJobsLength: number;
}): number {
  if (opts.closingMetaReady) return opts.closingTotal;
  if (opts.closingTotal > 0) return opts.closingTotal;
  return opts.facetSoon ?? opts.closingJobsLength;
}

/**
 * Homepage Closing seed panel. Allowed only before the first Closing meta settle,
 * and only while the aside has no day groups and is not loading a day.
 */
export function canShowClosingSeedFallback(opts: {
  closingEverSettled: boolean;
  hasDayGroups: boolean;
  closingDayLoading: boolean;
}): boolean {
  if (opts.closingEverSettled) return false;
  if (opts.hasDayGroups || opts.closingDayLoading) return false;
  return true;
}

/**
 * The rows the hook holds answer `listKey`. While a replacement search for a different query is
 * loading, they are kept (warming retry) but must not look like this query's results.
 */
export function listIsStale(opts: {
  listKey: string | null;
  queryKey: string;
  savedOnly: boolean;
  load: 'ready' | 'loading' | 'failed';
}): boolean {
  if (opts.savedOnly) return false;
  if (opts.load === 'failed') return false;
  if (opts.listKey === null) return false;
  return opts.listKey !== opts.queryKey;
}

/** Paging is allowed only for rows that answer the current query, with no replacement in flight. */
export function canLoadMore(opts: {
  savedOnly: boolean;
  loadingMore: boolean;
  load: 'ready' | 'loading' | 'failed';
  listStale: boolean;
  listLength: number;
  matchTotal: number;
}): boolean {
  if (opts.savedOnly || opts.loadingMore || opts.listStale) return false;
  if (opts.load === 'loading') return false;
  return opts.listLength < opts.matchTotal;
}

/**
 * Closing numbers and the aside belong to a previous query: a first meta has settled, this
 * query's has not arrived, and it has not failed either.
 */
export function isClosingPending(opts: {
  savedOnly: boolean;
  closingEverSettled: boolean;
  closingMetaReady: boolean;
  closingMetaFailed: boolean;
}): boolean {
  if (opts.savedOnly) return false;
  return opts.closingEverSettled && !opts.closingMetaReady && !opts.closingMetaFailed;
}