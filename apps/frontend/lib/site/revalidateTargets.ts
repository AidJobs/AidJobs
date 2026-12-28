import {
  CATALOGUE_CACHE_TAG,
  HOME_CACHE_TAG,
  LANDINGS_CACHE_TAG,
  SITEMAP_CACHE_TAG,
  landingCacheTag,
} from './catalogueCache';

/**
 * What one revalidate hook call refreshes (R-2). The backend's JSON body names the changed landing
 * paths and whether home and the sitemaps changed (apps/backend/app/catalogue_targets.py):
 *
 *   {"schema": 1, "scope": "targeted", "landings": ["/country/ke"], "home": true, "sitemap": false}
 *   {"schema": 1, "scope": "full", "reason": "..."}
 *
 * Anything else (no body from a backend before R-2, another schema, a malformed field) refreshes
 * the whole catalogue, as every call did before R-2. Never `revalidatePath('/', 'layout')` and
 * never job leaves.
 */

export const TARGETS_SCHEMA = 1;
export const MAX_TARGETED_LANDINGS = 1000;
const MAX_BODY_CHARS = 200_000;

export const HOME_PATHS = ['/', '/about'] as const;
export const SITEMAP_PATHS = ['/sitemap.xml', '/sitemap-index.xml'] as const;
/** Paths of a full refresh: the pre-R-2 list. */
export const CATALOGUE_REVALIDATE_PATHS = [...HOME_PATHS, ...SITEMAP_PATHS] as const;
/** Tags of a full refresh, the pre-R-2 catalogue tag included for pages cached before R-2. */
export const FULL_REFRESH_TAGS = [
  CATALOGUE_CACHE_TAG,
  HOME_CACHE_TAG,
  SITEMAP_CACHE_TAG,
  LANDINGS_CACHE_TAG,
] as const;

const LANDING_PATH_RE = /^\/(?:org|country|hubs|sector|function|role|state)\/[a-z0-9][a-z0-9-]{0,199}$/;

export type RevalidatePlan =
  | { scope: 'full'; reason: string; tags: string[]; paths: string[] }
  | { scope: 'targeted'; landings: number; tags: string[]; paths: string[] };

export function fullPlan(reason: string): RevalidatePlan {
  return { scope: 'full', reason, tags: [...FULL_REFRESH_TAGS], paths: [...CATALOGUE_REVALIDATE_PATHS] };
}

export function planFromBody(raw: string): RevalidatePlan {
  if (!raw.trim()) return fullPlan('no targets in the request');
  if (raw.length > MAX_BODY_CHARS) return fullPlan('targets too large');
  let body: unknown;
  try {
    body = JSON.parse(raw);
  } catch {
    return fullPlan('targets not JSON');
  }
  if (!body || typeof body !== 'object' || Array.isArray(body)) return fullPlan('targets not an object');
  const b = body as Record<string, unknown>;
  if (b.schema !== TARGETS_SCHEMA) return fullPlan('unknown targets schema');
  if (b.scope === 'full') return fullPlan(typeof b.reason === 'string' ? b.reason.slice(0, 200) : 'asked');
  if (b.scope !== 'targeted') return fullPlan('unknown targets scope');
  if (!Array.isArray(b.landings) || typeof b.home !== 'boolean' || typeof b.sitemap !== 'boolean') {
    return fullPlan('targets incomplete');
  }
  if (b.landings.length > MAX_TARGETED_LANDINGS) return fullPlan('too many landings');
  const tags = new Set<string>();
  for (const entry of b.landings) {
    if (typeof entry !== 'string') return fullPlan('invalid landing path');
    const path = entry.trim().toLowerCase();
    if (!LANDING_PATH_RE.test(path)) return fullPlan('invalid landing path');
    tags.add(landingCacheTag(path));
  }
  const landings = tags.size;
  const paths: string[] = [];
  if (b.home) {
    tags.add(HOME_CACHE_TAG);
    paths.push(...HOME_PATHS);
  }
  if (b.sitemap) {
    tags.add(SITEMAP_CACHE_TAG);
    paths.push(...SITEMAP_PATHS);
  }
  return { scope: 'targeted', landings, tags: [...tags], paths };
}
