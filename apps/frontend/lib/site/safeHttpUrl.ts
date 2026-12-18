/**
 * Return an absolute http(s) URL, or null when the value is missing or unsafe (T8-10).
 *
 * Admission is the primary gate; this is defense in depth for legacy rows and
 * every `href={…apply…}` sink. Protocol-relative, javascript:, data:, mailto:,
 * ftp:, file:, and relative paths all return null.
 */
export function safeHttpUrl(raw: unknown): string | null {
  if (typeof raw !== 'string') return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;
  try {
    const url = new URL(trimmed);
    const protocol = url.protocol.toLowerCase();
    if (protocol !== 'http:' && protocol !== 'https:') return null;
    if (!url.host) return null;
    return trimmed;
  } catch {
    return null;
  }
}
