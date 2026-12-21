import { NextRequest, NextResponse } from 'next/server';
import {
  clearedSessionCookieOptions,
  sessionCookieName,
  sessionRequestSecure,
} from '@/lib/adminSession';
import { isAmplifyPreviewEnv } from './amplifyPreviewEnv';

/**
 * T6-26 temporary expired-cookie fixture for a later Amplify preview no-sign-in HTTPS prove.
 *
 * Disabled by default (`false`). No env-var toggle, no real session token, no owner sign-in,
 * no backend call, and not a public failure-control endpoint. Only a dedicated later preview
 * prove package may temporarily flip this constant to true.
 */
export const PREVIEW_COOKIE_FIXTURE_ENABLED = false;

export type PreviewCookieFixtureOptions = {
  enabled?: boolean;
  env?: NodeJS.ProcessEnv;
};

export function handlePreviewCookieFixture(
  req: NextRequest,
  options: PreviewCookieFixtureOptions = {},
): NextResponse {
  const enabled = options.enabled ?? PREVIEW_COOKIE_FIXTURE_ENABLED;
  const isPreview = isAmplifyPreviewEnv(options.env ?? process.env);

  if (!enabled || !isPreview) {
    const notFound = NextResponse.json(
      { status: 'error', error: 'Not found' },
      { status: 404 },
    );
    notFound.headers.set('Cache-Control', 'private, no-store');
    notFound.headers.set('X-Robots-Tag', 'noindex, nofollow');
    return notFound;
  }

  const secure = sessionRequestSecure(req);
  const cookieName = sessionCookieName(secure);
  const cookieOptions = clearedSessionCookieOptions(secure);

  const response = NextResponse.json({
    ok: true,
    fixture: 'expired-admin-session-cookie',
    secure,
    cookieName,
  });
  response.headers.set('Cache-Control', 'private, no-store');
  response.headers.set('X-Robots-Tag', 'noindex, nofollow');
  response.cookies.set(cookieName, '', cookieOptions);
  return response;
}
