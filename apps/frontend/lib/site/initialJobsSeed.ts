import type { RawJob } from './jobs';
import type { DiscoveryFacets } from './discoverySearch';

/** Inline JSON seed on the homepage (UX-17 Phase 2 / UX-11 PR 3). */
export const INITIAL_JOBS_SCRIPT_ID = 'aidjobs-initial-jobs';

/** Optional bootstrap global set by `InitialJobsScript` before client bundle runs. */
export const INITIAL_JOBS_WINDOW_KEY = '__AIDJOBS_INITIAL_JOBS__';

declare global {
  interface Window {
    [INITIAL_JOBS_WINDOW_KEY]?: InitialJobsSeed | RawJob[];
  }
}

/** Server-rendered job rows kept for crawlers until the client list hydrates. */
export const INITIAL_JOBS_SEO_LIST_ID = 'aidjobs-initial-jobs-seo';

/**
 * UX-11 PR 3 seed: first discovery page + facet maps + open count.
 * Legacy shape was a bare `RawJob[]` — still accepted by the reader.
 */
export type InitialJobsSeed = {
  jobs: RawJob[];
  total: number;
  open_count: number;
  facets: DiscoveryFacets;
  /** W-1: when the backend answered the seed search (epoch ms); absent when unknown. */
  generated_at?: number;
};


/** Omit bulky title facet from the ISR-embedded seed; soft-revalidate still gets full facets. */
export function slimSeedFacetsForEmbed(facets: DiscoveryFacets): DiscoveryFacets {
  if (!facets || typeof facets !== 'object') return {};
  const { title: _omitTitle, ...rest } = facets;
  return { ...rest };
}

/** Escape JSON embedded in a `<script type="application/json">` body (moved to `safeJson.ts`, T8-01). */
export { jsonForScriptTag } from './safeJson';

function asSeed(parsed: unknown): InitialJobsSeed | null {
  if (Array.isArray(parsed)) {
    return {
      jobs: parsed as RawJob[],
      total: parsed.length,
      open_count: parsed.length,
      facets: {},
    };
  }
  if (!parsed || typeof parsed !== 'object') return null;
  const obj = parsed as Record<string, unknown>;
  if (!Array.isArray(obj.jobs)) return null;
  const facets =
    obj.facets && typeof obj.facets === 'object' ? (obj.facets as DiscoveryFacets) : {};
  const total = typeof obj.total === 'number' ? obj.total : obj.jobs.length;
  const open_count = typeof obj.open_count === 'number' ? obj.open_count : total;
  const seed: InitialJobsSeed = {
    jobs: obj.jobs as RawJob[],
    total,
    open_count,
    facets,
  };
  if (typeof obj.generated_at === 'number' && Number.isFinite(obj.generated_at)) {
    seed.generated_at = obj.generated_at;
  }
  return seed;
}

/** Read the homepage seed after parse; safe when the element is missing or invalid. */
export function readInitialJobsFromDom(): InitialJobsSeed | null {
  if (typeof window !== 'undefined') {
    const fromWin = window[INITIAL_JOBS_WINDOW_KEY];
    const seeded = asSeed(fromWin);
    if (seeded) return seeded;
  }
  if (typeof document === 'undefined') return null;
  const el = document.getElementById(INITIAL_JOBS_SCRIPT_ID);
  if (!el?.textContent) return null;
  try {
    return asSeed(JSON.parse(el.textContent));
  } catch {
    return null;
  }
}
