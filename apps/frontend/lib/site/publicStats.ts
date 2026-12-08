import { backendOrigin, OPEN_JOBS_TIMEOUT_MS } from './loadJobs';
import { searchDiscoveryPage, type DiscoveryPageResult } from './discoverySearch';

/** Live catalogue counts for citations (About, llms.txt, JSON-LD, homepage). */
export type PublicCatalogStats = {
  openRoles: number;
  organisations: number;
};

/** Derive counts from a discovery page that requested facets (+ optional open_count). */
export function statsFromDiscovery(page: DiscoveryPageResult): PublicCatalogStats | null {
  const openRoles =
    typeof page.open_count === 'number' && page.open_count >= 0
      ? page.open_count
      : typeof page.total === 'number' && page.total >= 0
        ? page.total
        : null;
  const orgMap = page.facets.org ?? {};
  const organisations = Object.keys(orgMap).length;
  if (openRoles === null || organisations < 1) return null;
  return { openRoles, organisations };
}

/**
 * One light discovery call (size 1 + facets) for citeable open-role and org counts.
 * Returns null when the backend is cold or the payload is incomplete — callers omit stats.
 */
export async function loadPublicCatalogStats(options?: {
  origin?: string;
  timeoutMs?: number;
  fetchImpl?: typeof fetch;
}): Promise<PublicCatalogStats | null> {
  const building = process.env.NEXT_PHASE === 'phase-production-build';
  const timeoutMs = options?.timeoutMs ?? (building ? 40_000 : OPEN_JOBS_TIMEOUT_MS);
  try {
    const page = await searchDiscoveryPage({
      origin: options?.origin ?? backendOrigin(),
      timeoutMs,
      page: 1,
      size: 1,
      filters: {
        discovery: true,
        sort: 'recommended',
        facets: true,
        includeOpenCount: true,
      },
      fetchImpl: options?.fetchImpl,
      maxRetries: building ? 1 : 2,
    });
    return statsFromDiscovery(page);
  } catch {
    return null;
  }
}

export function formatStatsLine(stats: PublicCatalogStats): string {
  const roles = stats.openRoles === 1 ? '1 open role' : `${stats.openRoles} open roles`;
  const orgs =
    stats.organisations === 1 ? '1 organisation' : `${stats.organisations} organisations`;
  return `Live catalogue: ${roles} across ${orgs}.`;
}
