import {
  formatAmplifyEnvIssues,
  isAmplifyPreviewEnv,
  validatePreviewSiteUrl,
} from './amplifyPreviewEnv';

/** Canonical production host; only this host may be indexed when SITE_INDEXABLE is true. */
export const CANONICAL_HOST = 'www.aidjobs.co';

/**
 * Resolve the public address of the site.
 * On Amplify preview only (server-side), fail closed — never fall back to the Vercel host
 * and always reject www.aidjobs.co / aid-jobs-frontend.vercel.app.
 * Vercel, stub CI, local dev, and browser bundles stay unchanged.
 */
export function resolveSiteUrl(env?: NodeJS.ProcessEnv): string {
  if (typeof window === 'undefined' && isAmplifyPreviewEnv(env)) {
    const check = validatePreviewSiteUrl(env);
    if (!check.ok) {
      throw new Error(formatAmplifyEnvIssues(check.issues));
    }
    return check.value;
  }
  // Next only inlines public settings in client bundles via direct process.env references.
  const site = env ? env.NEXT_PUBLIC_SITE_URL : process.env.NEXT_PUBLIC_SITE_URL;
  return (site || 'https://aid-jobs-frontend.vercel.app').replace(/\/+$/, '');
}

/** The public address of the site; one setting, so connecting the domain changes one value. */
export const SITE_URL = resolveSiteUrl();

/** Search engines may index the canonical host when this is "true" (UX early public cutover). */
export const SITE_INDEXABLE =
  !(typeof window === 'undefined' && isAmplifyPreviewEnv(process.env)) &&
  process.env.NEXT_PUBLIC_SITE_INDEXABLE === 'true';

/** Public home path after the UX-29 switch. */
export const HOME_PATH = '/';

/** Whether this request host+path may be indexed when SITE_INDEXABLE is true. */
export function mayIndexHost(host: string, pathname: string): boolean {
  const h = host.split(':')[0].toLowerCase();
  if (h !== CANONICAL_HOST) return false;
  if (pathname.startsWith('/admin') || pathname.startsWith('/api')) return false;
  return true;
}
