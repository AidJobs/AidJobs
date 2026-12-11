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
