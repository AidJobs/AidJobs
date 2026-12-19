import { createHash, timingSafeEqual } from 'crypto';
import { revalidatePath, revalidateTag } from 'next/cache';
import { CATALOGUE_CACHE_TAG } from '@/lib/site/catalogueCache';

export const dynamic = 'force-dynamic';

const SECRET_HEADER = 'x-aidjobs-revalidate-secret';

/** Catalogue paths only. Never `revalidatePath('/', 'layout')` and never job leaves. */
export const CATALOGUE_REVALIDATE_PATHS = ['/', '/about', '/sitemap.xml', '/sitemap-index.xml'] as const;

function secretsMatch(provided: string, expected: string): boolean {
  const a = createHash('sha256').update(provided).digest();
  const b = createHash('sha256').update(expected).digest();
  return timingSafeEqual(a, b);
}

function unauthorized(): Response {
  return new Response('unauthorized', {
    status: 401,
    headers: { 'Cache-Control': 'private, no-store' },
  });
}

export async function POST(request: Request): Promise<Response> {
  const expected = (process.env.AIDJOBS_REVALIDATE_SECRET ?? '').trim();
  const provided = (request.headers.get(SECRET_HEADER) ?? '').trim();
  if (!expected || !provided || !secretsMatch(provided, expected)) {
    return unauthorized();
  }

  revalidateTag(CATALOGUE_CACHE_TAG, 'max');
  for (const path of CATALOGUE_REVALIDATE_PATHS) {
    revalidatePath(path);
  }

  return Response.json(
    { ok: true, tag: CATALOGUE_CACHE_TAG, paths: [...CATALOGUE_REVALIDATE_PATHS] },
    { headers: { 'Cache-Control': 'private, no-store' } },
  );
}
