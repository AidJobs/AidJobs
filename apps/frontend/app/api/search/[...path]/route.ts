/**
 * T6-04: authenticated search proxy (replaces next.config `/api/search` rewrite).
 * Injects X-AidJobs-Edge-Key + optional X-AidJobs-Client-Ip via backendProxy.
 * `/api/search/status` keeps its dedicated route file (more specific).
 */
import { NextRequest, NextResponse } from 'next/server';
import { proxyToBackend, readJsonBody, statusErrorBody } from '@/lib/backendProxy';

export const dynamic = 'force-dynamic';

const ALLOWED = new Set(['query', 'parse', 'autocomplete', 'facets']);

function backendPath(req: NextRequest, parts: string[]): string | null {
  if (parts.length !== 1 || !ALLOWED.has(parts[0])) return null;
  const qs = req.nextUrl.search || '';
  return `/api/search/${parts[0]}${qs}`;
}

export async function GET(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path: parts } = await ctx.params;
  const path = backendPath(req, parts ?? []);
  if (!path) {
    return NextResponse.json({ status: 'error', error: 'Not found' }, { status: 404 });
  }
  return proxyToBackend({
    route: `GET /api/search/${parts[0]}`,
    path,
    method: 'GET',
    errorBody: statusErrorBody,
    incoming: req,
  });
}

export async function POST(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path: parts } = await ctx.params;
  const path = backendPath(req, parts ?? []);
  if (!path) {
    return NextResponse.json({ status: 'error', error: 'Not found' }, { status: 404 });
  }
  const parsed = await readJsonBody(req, statusErrorBody);
  if (!parsed.ok) return parsed.response;
  return proxyToBackend({
    route: `POST /api/search/${parts[0]}`,
    path,
    method: 'POST',
    body: parsed.value,
    errorBody: statusErrorBody,
    incoming: req,
  });
}
