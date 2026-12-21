import type { LandingKind } from './landings';
import { isAmplifyPreviewEnv } from './amplifyPreviewEnv';

export type Lg1Window = {
  /** Absolute ISO-8601 UTC start timestamp (inclusive), e.g. '2026-12-22T12:00:00Z'. */
  readonly startUtc: string;
  /** Absolute ISO-8601 UTC end timestamp (exclusive), e.g. '2026-12-22T12:15:00Z'. */
  readonly endUtc: string;
};

/**
 * T6-26 LG-1 last-good fallback hook for Amplify preview `/country/us` proves.
 *
 * Default state: disabled (`null`). No env-var toggle, no in-memory state.
 * Only a later dedicated LG-1 preview package may bake an explicit absolute UTC window here.
 */
export const BAKED_LG1_US_WINDOW: Lg1Window | null = null;

const STRICT_UTC_ISO_RE =
  /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?(?:Z|[+-]00:00)$/;

export function parseStrictUtcMs(iso: string): number | null {
  if (typeof iso !== 'string' || !STRICT_UTC_ISO_RE.test(iso)) return null;
  const ms = Date.parse(iso);
  return Number.isFinite(ms) ? ms : null;
}

export function isLg1WindowActive(
  window: Lg1Window | null,
  nowMs: number = Date.now(),
): boolean {
  if (!window) return false;
  const startMs = parseStrictUtcMs(window.startUtc);
  const endMs = parseStrictUtcMs(window.endUtc);
  if (startMs === null || endMs === null || endMs <= startMs) return false;
  return nowMs >= startMs && nowMs < endMs;
}

export type MaybeThrowLg1Options = {
  window?: Lg1Window | null;
  nowMs?: number;
  env?: NodeJS.ProcessEnv;
};

/**
 * Preview-only fault hook invoked in the `/country/us` server path before the backend fetch.
 * Shared by both `generateMetadata` and `Page` via `landingRoute.tsx`'s `loadFor()`.
 */
export function maybeThrowPreviewLg1(
  kind: LandingKind,
  slug: string,
  options: MaybeThrowLg1Options = {},
): void {
  if (!isAmplifyPreviewEnv(options.env ?? process.env)) return;
  if (kind !== 'country' || slug.toLowerCase() !== 'us') return;
  const window = options.window !== undefined ? options.window : BAKED_LG1_US_WINDOW;
  if (!isLg1WindowActive(window, options.nowMs)) return;
  throw new Error('T6-26 LG-1 preview fault window active for /country/us');
}
