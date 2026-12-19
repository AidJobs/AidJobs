/**
 * Drop twitchy `last_seen_at` from ISR HTML and the homepage seed.
 * Live browser discovery still carries the field for Freshness. Sitemap lastmod keeps it.
 */
export function omitCachedLastSeenAt<T extends object>(row: T): Omit<T, 'last_seen_at'> {
  if (!row || typeof row !== 'object' || !('last_seen_at' in row)) {
    return row as Omit<T, 'last_seen_at'>;
  }
  const { last_seen_at: _omit, ...rest } = row as T & { last_seen_at?: unknown };
  return rest;
}
