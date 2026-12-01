/** Canonical production host; only this host may be indexed when SITE_INDEXABLE is true. */
export const CANONICAL_HOST = 'www.aidjobs.co';

/** The public address of the site; one setting, so connecting the domain changes one value. */
export const SITE_URL = (process.env.NEXT_PUBLIC_SITE_URL || 'https://aid-jobs-frontend.vercel.app').replace(/\/+$/, '');

/** Search engines may index the canonical host when this is "true" (UX early public cutover). */
export const SITE_INDEXABLE = process.env.NEXT_PUBLIC_SITE_INDEXABLE === 'true';

/** Public home path after the UX-29 switch. */
export const HOME_PATH = '/';

/** Whether this request host+path may be indexed when SITE_INDEXABLE is true. */
export function mayIndexHost(host: string, pathname: string): boolean {
  const h = host.split(':')[0].toLowerCase();
  if (h !== CANONICAL_HOST) return false;
  if (pathname.startsWith('/admin') || pathname.startsWith('/api')) return false;
  return true;
}
