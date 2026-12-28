import { pathFor, type LandingKind } from './landingPaths';

/**
 * ISR cache tags (R-2). The revalidate hook names the landings, home and sitemaps that changed;
 * job leaves stay untagged.
 */

/** Catalogue-wide tag of fetches cached before R-2; refreshed only by a full refresh. */
export const CATALOGUE_CACHE_TAG = 'catalogue';

/** Home discovery answers (the About stats and llms.txt read the same answers). */
export const HOME_CACHE_TAG = 'catalogue-home';

/** Sitemap inputs: the open-job feed and the landings catalogue list. */
export const SITEMAP_CACHE_TAG = 'catalogue-sitemap';

/** Every landing detail fetch; refreshed only by a full refresh. */
export const LANDINGS_CACHE_TAG = 'landings';

/** Page / landing ISR window: 6 hours. Segment exports must stay numeric literals. */
export const PAGE_REVALIDATE_S = 21600;

/** Sitemap ISR window: 1 hour, close to the catalogue idle rebuild gap. */
export const SITEMAP_REVALIDATE_S = 3600;

type NextCache = { revalidate: number; tags: string[] };

/** One landing's tag, from its site path (`/hubs/un`, `/country/ke`). */
export function landingCacheTag(path: string): string {
  return `landing:${path.trim().toLowerCase()}`;
}

export function landingNext(kind: LandingKind, slug: string): NextCache {
  return {
    revalidate: PAGE_REVALIDATE_S,
    tags: [landingCacheTag(pathFor(kind, slug.trim().toLowerCase())), LANDINGS_CACHE_TAG],
  };
}

export function homeNext(): NextCache {
  return { revalidate: PAGE_REVALIDATE_S, tags: [HOME_CACHE_TAG] };
}

export function sitemapNext(): NextCache {
  return { revalidate: SITEMAP_REVALIDATE_S, tags: [SITEMAP_CACHE_TAG] };
}
