/**
 * W-1 (owner decision 10, 26 December 2026): filter-only and browse search answers may sit in the
 * Amplify edge cache for about a minute. The edge cache key holds the full query string and no
 * cookies (proved on www before this change), so each filter set gets its own copy, and the copy
 * is the same for every visitor. Free-text searches are never cached.
 */

export const SHARED_SEARCH_CACHING = 'public, s-maxage=60, stale-while-revalidate=300';

/** True when any `q` value has text after trimming (the backend's only free-text parameter). */
export function hasFreeText(params: URLSearchParams): boolean {
  return params.getAll('q').some((value) => value.trim() !== '');
}

/**
 * Cache-Control for a successful no-text answer; null keeps the default. A warming or empty index
 * answers 200 too, and callers poll it, so those are not cached.
 */
export function sharedSearchCaching(body: object): string | null {
  const { status, data } = body as { status?: unknown; data?: unknown };
  if (status !== 'ok' || !data || typeof data !== 'object') return null;
  const { source, items } = data as { source?: unknown; items?: unknown };
  if (source === 'warming' || source === 'none' || !Array.isArray(items)) return null;
  return SHARED_SEARCH_CACHING;
}
