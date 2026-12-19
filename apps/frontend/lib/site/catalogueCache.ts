/** Shared ISR cache tag for catalogue surfaces (home, landings, sitemap). Job leaves stay untagged. */
export const CATALOGUE_CACHE_TAG = 'catalogue';

/** Page / landing ISR window: 6 hours. Segment exports must stay numeric literals. */
export const PAGE_REVALIDATE_S = 21600;

/** Sitemap ISR window: 1 hour, close to the catalogue idle rebuild gap. */
export const SITEMAP_REVALIDATE_S = 3600;

export function catalogueNext(revalidate: number): { revalidate: number; tags: string[] } {
  return { revalidate, tags: [CATALOGUE_CACHE_TAG] };
}
