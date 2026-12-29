/** Shared settings and helpers for the site's calls to the backend. */

import { isAmplifyPreviewEnv, requirePreviewApiOrigin } from './amplifyPreviewEnv';

/** The backend's page-size limit for `/api/search/query`. */
export const PAGE_SIZE = 100;

/** Default server timeout for the site's backend calls (under Vercel `maxDuration` 60s). */
export const OPEN_JOBS_TIMEOUT_MS = 55_000;

/**
 * After Render cold start the UX-11 index answers `source=warming` until rebuild finishes.
 * Poll the same search URL (not healthz) with a fixed delay; ~12 × 2.5s ≈ 30s cap.
 */
export const WARMING_RETRY_DELAY_MS = 2500;
export const WARMING_MAX_ATTEMPTS = 12;

export function backendOrigin(env?: NodeJS.ProcessEnv): string {
  if (isAmplifyPreviewEnv(env)) return requirePreviewApiOrigin(env);
  const api = env ? env.NEXT_PUBLIC_API_URL : process.env.NEXT_PUBLIC_API_URL;
  return (api || 'http://localhost:8000').replace(/\/api\/?$/, '').replace(/\/+$/, '');
}

/** Backoff for attempt index 0..n after a retryable failure; caps at 4s; honours Retry-After seconds. */
export function retryDelayMs(attempt: number, retryAfterHeader: string | null): number {
  if (retryAfterHeader) {
    const sec = Number(retryAfterHeader);
    if (Number.isFinite(sec) && sec >= 0) return Math.min(Math.ceil(sec * 1000), 10_000);
  }
  return Math.min(250 * 2 ** attempt, 4_000);
}
