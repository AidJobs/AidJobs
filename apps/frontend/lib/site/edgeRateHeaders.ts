/**
 * T6-04: server-only edge identity for backend rate limits.
 * Never expose AIDJOBS_EDGE_RATE_SECRET to the browser (not NEXT_PUBLIC_*).
 */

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

export function edgeRateSecret(): string | undefined {
  if (typeof window !== 'undefined') return undefined;
  const value = process.env.AIDJOBS_EDGE_RATE_SECRET;
  if (!value || !value.trim()) return undefined;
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
    const h = await headers();
    const fromXff = parseSingleClientIp(h.get('x-forwarded-for')?.split(',')[0] ?? null);
    if (fromXff) return fromXff;
    return parseSingleClientIp(h.get('x-real-ip'));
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
  const xff = request.headers.get('x-forwarded-for');
  const first = xff ? xff.split(',')[0] : null;
  return parseSingleClientIp(first) ?? parseSingleClientIp(request.headers.get('x-real-ip'));
}
