/** Canonical public job URLs: `/jobs/{slug}-{uuid}` (UX-24). */

const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const SLUG_ID_RE =
  /^(.+)-([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/i;

export function isJobId(value: string): boolean {
  return UUID_RE.test(value);
}

/** Readable path segment from a job title; never empty. */
export function slugifyJobTitle(title: string): string {
  const slug = title
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 80)
    .replace(/-+$/g, '');
  return slug || 'job';
}

export function jobPath(title: string, id: string): string {
  return `/jobs/${slugifyJobTitle(title)}-${id}`;
}

export type ParsedJobSlugId = { slug: string; id: string };

/** Parse the dynamic `[slugId]` segment into slug + database id. */
export function parseJobSlugId(slugId: string): ParsedJobSlugId | null {
  const match = slugId.match(SLUG_ID_RE);
  if (!match) return null;
  return { slug: match[1], id: match[2] };
}
