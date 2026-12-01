import { NextResponse } from 'next/server';
import type { NextRequest } from 'next/server';
import { mayIndexHost } from '@/lib/site/siteUrl';

/**
 * Host-scoped indexing for early public launch:
 * - SITE_INDEXABLE unset/false → noindex everywhere (also set in next.config headers)
 * - SITE_INDEXABLE true → index only on www.aidjobs.co; noindex admin, API, and every other host
 */
export function middleware(request: NextRequest) {
  const indexable = process.env.NEXT_PUBLIC_SITE_INDEXABLE === 'true';
  const host = request.headers.get('host') || '';
  const path = request.nextUrl.pathname;
  const response = NextResponse.next();

  if (!indexable || !mayIndexHost(host, path)) {
    response.headers.set('X-Robots-Tag', 'noindex, nofollow');
  }
  return response;
}

export const config = {
  matcher: ['/((?!_next/static|_next/image|.*\\..*).*)'],
};
