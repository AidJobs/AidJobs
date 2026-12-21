import { NextRequest } from 'next/server';
import { handlePreviewCookieFixture } from '@/lib/site/previewCookieFixture';

export const dynamic = 'force-dynamic';

/**
 * T6-26 temporary Amplify-preview-only expired-cookie fixture (disabled by default → 404).
 * Exercises lib/adminSession.ts helpers without any session token or backend call.
 */
export async function GET(req: NextRequest) {
  return handlePreviewCookieFixture(req);
}
