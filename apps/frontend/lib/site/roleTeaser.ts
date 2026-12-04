/**
 * Short role overview for the job panel (demo “role summary”).
 * Full description stays on the job leaf for SEO.
 */

const DEFAULT_MAX = 420;

/** Collapse whitespace and trim to a sentence-aware teaser. */
export function roleTeaser(
  description: string | null | undefined,
  fallback: string,
  maxChars: number = DEFAULT_MAX,
): string {
  const raw = (description ?? '').replace(/\s+/g, ' ').trim();
  if (!raw) return fallback.trim();
  if (raw.length <= maxChars) return raw;

  const slice = raw.slice(0, maxChars);
  const lastStop = Math.max(slice.lastIndexOf('. '), slice.lastIndexOf('? '), slice.lastIndexOf('! '));
  // Prefer ending on a sentence if we kept a meaningful share of the budget.
  if (lastStop >= Math.min(24, Math.floor(maxChars * 0.25))) {
    return slice.slice(0, lastStop + 1).trim();
  }
  const lastSpace = slice.lastIndexOf(' ');
  const cut = lastSpace > 40 ? slice.slice(0, lastSpace) : slice;
  return `${cut.trim()}…`;
}
