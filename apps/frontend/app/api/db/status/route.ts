import { NextRequest } from 'next/server';
import { proxyToBackend, statusErrorBody } from '@/lib/backendProxy';

export const dynamic = 'force-dynamic';

export async function GET(req: NextRequest) {
  return proxyToBackend({
    route: 'GET /api/db/status',
    path: '/api/db/status',
    errorBody: statusErrorBody,
    noStore: true,
    incoming: req,
  });
}
