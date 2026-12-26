/**
 * T6-04: server-only edge identity for backend rate limits.
 * Never expose AIDJOBS_EDGE_RATE_SECRET to the browser (not NEXT_PUBLIC_*).
 */

import { isAmplifyEnv } from './amplifyPreviewEnv';

export const EDGE_KEY_HEADER = 'X-AidJobs-Edge-Key';
export const CLIENT_IP_HEADER = 'X-AidJobs-Client-Ip';

/** First hop only; reject empty, lists, and non-IP shapes. */
export function parseSingleClientIp(raw: string | null | undefined): string | null {
  if (!raw) return null;
  const candidate = raw.trim();
  if (!candidate || candidate.includes(',') || /\s/.test(candidate)) return null;
  let value = candidate;
  if (value.startsWith('[') && value.endsWith(']')) value = value.slice(1, -1);
  // IPv4
  if (/^(?:\d{1,3}\.){3}\d{1,3}$/.test(value)) {
    const parts = value.split('.').map((p) => Number(p));
    if (parts.every((n) => Number.isInteger(n) && n >= 0 && n <= 255)) return value;
    return null;
  }
  // Loose IPv6 (has colon, hex + colon only)
  if (value.includes(':') && /^[0-9a-fA-F:]+$/.test(value)) return value;
  return null;
}

/**
 * Amplify appends the visitor and then its three proxies to X-Forwarded-For, so the visitor is
 * the fourth entry from the end. Anything before it was sent by the visitor and can be forged.
 * https://github.com/aws-amplifygen3/amplifygen3 (packages/adapters/js/packages/nodejs/README.md)
 */
const AMPLIFY_FORWARDED_HOPS = 4;

/**
 * The visitor's address from the proxy headers, or null when it cannot be trusted. Null shares
 * the website's own rate-limit bucket. Vercel overwrites X-Forwarded-For, so its first entry is safe.
 */
export function visitorIpFromHeaders(
  headers: { get(name: string): string | null },
  env: NodeJS.ProcessEnv = process.env,
): string | null {
  const hops = headers.get('x-forwarded-for')?.split(',') ?? [];
  if (isAmplifyEnv(env)) return parseSingleClientIp(hops[hops.length - AMPLIFY_FORWARDED_HOPS]);
  return parseSingleClientIp(hops[0]) ?? parseSingleClientIp(headers.get('x-real-ip'));
}

let warnedMissingSecret = false;

export function edgeRateSecret(): string | undefined {
  if (typeof window !== 'undefined') return undefined;
  const value = process.env.AIDJOBS_EDGE_RATE_SECRET;
  if (!value || !value.trim()) {
    if (!warnedMissingSecret) {
      warnedMissingSecret = true;
      console.warn(
        'AIDJOBS_EDGE_RATE_SECRET is not set: server requests to the API carry no edge key, ' +
          'so the backend rate-limits them as direct callers.',
      );
    }
    return undefined;
  }
  return value.trim();
}

/**
 * Read the visitor address from incoming request headers when present.
 * Safe outside a Next request (returns null).
 */
export async function resolveVisitorClientIp(
  explicit?: string | null,
): Promise<string | null> {
  if (explicit !== undefined && explicit !== null) {
    return parseSingleClientIp(explicit);
  }
  if (typeof window !== 'undefined') return null;
  try {
    const { headers } = await import('next/headers');
    return visitorIpFromHeaders(await headers());
  } catch {
    return null;
  }
}

/**
 * Headers for server→API fetches. Browser callers get only `extra` (no secret).
 */
export async function edgeRateHeaders(
  extra?: HeadersInit,
  options?: { clientIp?: string | null; omitClientIp?: boolean },
): Promise<Headers> {
  const headers = new Headers(extra);
  const secret = edgeRateSecret();
  if (!secret) return headers;
  headers.set(EDGE_KEY_HEADER, secret);
  // ISR Data Cache keys include request headers; skip visitor IP so crawler addresses do not split the cache.
  if (options?.omitClientIp) return headers;
  const clientIp = await resolveVisitorClientIp(options?.clientIp);
  if (clientIp) headers.set(CLIENT_IP_HEADER, clientIp);
  return headers;
}

/**
 * Sync variant when the caller already resolved the client IP (Route Handlers).
 * Still no-ops in the browser.
 */
export function edgeRateHeadersSync(
  extra?: HeadersInit,
  clientIp?: string | null,
): Headers {
  const headers = new Headers(extra);
  const secret = edgeRateSecret();
  if (!secret) return headers;
  headers.set(EDGE_KEY_HEADER, secret);
  const parsed = parseSingleClientIp(clientIp ?? null);
  if (parsed) headers.set(CLIENT_IP_HEADER, parsed);
  return headers;
}

/** Client IP from a Route Handler / middleware request. */
export function clientIpFromRequest(request: Request): string | null {
  return visitorIpFromHeaders(request.headers);
}
