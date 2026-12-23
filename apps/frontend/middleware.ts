import { NextResponse } from 'next/server';
import type { NextRequest } from 'next/server';
import { isAmplifyEnv } from '@/lib/site/amplifyPreviewEnv';
import { mayIndexHost } from '@/lib/site/siteUrl';

/**
 * Amplify calls middleware with its own compute address in Host and the visitor's host in
 * X-Forwarded-Host. Its adapter restores Host for pages only, so middleware reads it here.
 */
function visitorHost(request: NextRequest): string {
  const forwarded = isAmplifyEnv()
    ? request.headers.get('x-forwarded-host')?.split(',')[0].trim()
    : undefined;
  return forwarded || request.headers.get('host') || '';
}

/**
 * Host-scoped indexing for early public launch:
 * - SITE_INDEXABLE unset/false → noindex everywhere (also set in next.config headers)
 * - SITE_INDEXABLE true → index only on www.aidjobs.co; noindex admin, API, and every other host
 */
export function middleware(request: NextRequest) {
  const path = request.nextUrl.pathname;
  // Next `generateSitemaps` does not emit `/sitemap.xml`; serve the hand-built index instead.
  // Matcher normally skips dotted paths — `/sitemap.xml` is listed explicitly below.
  if (path === '/sitemap.xml') {
    const url = request.nextUrl.clone();
    url.pathname = '/sitemap-index.xml';
    return NextResponse.rewrite(url);
  }

  const indexable = process.env.NEXT_PUBLIC_SITE_INDEXABLE === 'true';
  const host = visitorHost(request);
  const response = NextResponse.next();

  if (!indexable || !mayIndexHost(host, path)) {
    response.headers.set('X-Robots-Tag', 'noindex, nofollow');
  }
  return response;
}

export const config = {
  matcher: ['/((?!_next/static|_next/image|.*\\..*).*)', '/sitemap.xml'],
};
