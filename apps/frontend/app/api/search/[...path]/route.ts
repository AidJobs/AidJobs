/**
 * T6-04: authenticated search proxy (replaces next.config `/api/search` rewrite).
 * Injects X-AidJobs-Edge-Key + optional X-AidJobs-Client-Ip via backendProxy.
 * `/api/search/status` keeps its dedicated route file (more specific).
 * W-1: a successful GET query without free text may be edge-cached for 60 s (searchEdgeCache);
 * every other answer says no-store, so CloudFront's default error caching cannot keep it.
 */
import { NextRequest, NextResponse } from 'next/server';
import { proxyToBackend, readJsonBody, statusErrorBody } from '@/lib/backendProxy';
import { hasFreeText, sharedSearchCaching } from '@/lib/site/searchEdgeCache';

export const dynamic = 'force-dynamic';

const ALLOWED = new Set(['query', 'facets']);

function backendPath(req: NextRequest, parts: string[]): string | null {
  if (parts.length !== 1 || !ALLOWED.has(parts[0])) return null;
  const qs = req.nextUrl.search || '';
  return `/api/search/${parts[0]}${qs}`;
}

function notFound(): NextResponse {
  const response = NextResponse.json({ status: 'error', error: 'Not found' }, { status: 404 });
  response.headers.set('Cache-Control', 'no-store');
  return response;
}

export async function GET(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path: parts } = await ctx.params;
  const path = backendPath(req, parts ?? []);
  if (!path) return notFound();
  const shareable = parts[0] === 'query' && !hasFreeText(req.nextUrl.searchParams);
  return proxyToBackend({
    route: `GET /api/search/${parts[0]}`,
    path,
    method: 'GET',
    errorBody: statusErrorBody,
    incoming: req,
    noStore: true,
    sharedCaching: shareable ? sharedSearchCaching : undefined,
  });
}

export async function POST(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path: parts } = await ctx.params;
  const path = backendPath(req, parts ?? []);
  if (!path) return notFound();
  const parsed = await readJsonBody(req, statusErrorBody);
  if (!parsed.ok) {
    parsed.response.headers.set('Cache-Control', 'no-store');
    return parsed.response;
  }
  return proxyToBackend({
    route: `POST /api/search/${parts[0]}`,
    path,
    method: 'POST',
    body: parsed.value,
    errorBody: statusErrorBody,
    incoming: req,
    noStore: true,
  });
}
