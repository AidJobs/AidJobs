#!/usr/bin/env node
/**
 * Minimal localhost stub for frontend `next build` / CI (T1-07).
 * Zero runtime deps — Node `http` only. Do not point at production.
 *
 * Usage:
 *   node apps/frontend/scripts/ci-stub-backend.mjs
 *   AIDJOBS_STUB_PORT=18080 node apps/frontend/scripts/ci-stub-backend.mjs
 *
 * Then: NEXT_PUBLIC_API_URL=http://127.0.0.1:18080 npm run build --workspace=@aidjobs/frontend
 *
 * Writes the bound port to stdout as `AIDJOBS_STUB_READY port=<n>` and exits only on SIGINT/SIGTERM.
 */
import http from 'node:http';

const HOST = '127.0.0.1';
const PORT = Number(process.env.AIDJOBS_STUB_PORT || 18080);

const SEARCH_CARD = {
  id: '11111111-1111-4111-8111-111111111111',
  org_name: 'Example Nonprofit',
  title: 'Program Officer',
  location_raw: 'Washington, DC',
  country_iso: 'US',
  is_remote: false,
  deadline: '2027-06-01',
  apply_url: 'https://example.org/apply/program-officer',
  last_seen_at: '2026-12-01T12:00:00+00:00',
  org_type: 'nonprofit',
  ein_verified: true,
  facts: {},
};

const CATALOG_ITEM = {
  kind: 'country',
  slug: 'us',
  label: 'United States',
  count: 1,
  org_count: 1,
  indexable: true,
  path: '/country/us',
  last_seen_at: '2026-12-01T12:00:00+00:00',
};

const LANDING_JOB = {
  id: SEARCH_CARD.id,
  org_name: SEARCH_CARD.org_name,
  title: SEARCH_CARD.title,
  location_raw: SEARCH_CARD.location_raw,
  country_iso: SEARCH_CARD.country_iso,
  us_state: 'DC',
  is_remote: false,
  deadline: SEARCH_CARD.deadline,
  apply_url: SEARCH_CARD.apply_url,
  last_seen_at: SEARCH_CARD.last_seen_at,
  facts: {},
};

const PUBLIC_JOB = {
  id: SEARCH_CARD.id,
  org_name: SEARCH_CARD.org_name,
  title: SEARCH_CARD.title,
  location_raw: SEARCH_CARD.location_raw,
  country_iso: SEARCH_CARD.country_iso,
  is_remote: false,
  locations: ['Washington, DC'],
  deadline: SEARCH_CARD.deadline,
  apply_url: SEARCH_CARD.apply_url,
  last_seen_at: SEARCH_CARD.last_seen_at,
  posted_on: '2026-11-01',
  created_at: '2026-11-01T00:00:00+00:00',
  first_seen_at: '2026-11-01T00:00:00+00:00',
  working_end_at: '2027-06-01',
  description: 'A nonprofit program officer role.',
  contract_type: null,
  work_modality: null,
  salary_range_text: null,
  facts: {},
  valid_through: '2027-06-01',
  date_posted: '2026-11-01',
};

function json(res, status, body) {
  const payload = JSON.stringify(body);
  res.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'content-length': Buffer.byteLength(payload),
  });
  res.end(payload);
}

function searchEnvelope(url) {
  const page = Number(url.searchParams.get('page') || 1);
  const size = Number(url.searchParams.get('size') || 20);
  return {
    status: 'ok',
    data: {
      items: [SEARCH_CARD],
      total: 1,
      page,
      size,
      source: 'index',
      facets: {},
      open_count: 1,
    },
    error: null,
  };
}

const server = http.createServer((req, res) => {
  const url = new URL(req.url || '/', `http://${HOST}:${PORT}`);
  const { pathname } = url;

  if (req.method === 'GET' && pathname === '/api/healthz') {
    return json(res, 200, { status: 'ok' });
  }

  if (req.method === 'GET' && pathname === '/api/search/query') {
    return json(res, 200, searchEnvelope(url));
  }

  if (req.method === 'GET' && pathname === '/api/public/landings') {
    return json(res, 200, {
      status: 'ok',
      data: { items: [CATALOG_ITEM], index_on: 3 },
      error: null,
    });
  }

  const landingMatch = pathname.match(/^\/api\/public\/landings\/([^/]+)\/([^/]+)$/);
  if (req.method === 'GET' && landingMatch) {
    const kind = decodeURIComponent(landingMatch[1]);
    const slug = decodeURIComponent(landingMatch[2]);
    return json(res, 200, {
      status: 'ok',
      data: {
        ...CATALOG_ITEM,
        kind,
        slug,
        path: `/${kind}/${slug}`,
        jobs: [LANDING_JOB],
      },
      error: null,
    });
  }

  const jobMatch = pathname.match(/^\/api\/jobs\/([^/]+)\/public$/);
  if (req.method === 'GET' && jobMatch) {
    return json(res, 200, {
      status: 'ok',
      lifecycle: 'open',
      data: { ...PUBLIC_JOB, id: decodeURIComponent(jobMatch[1]) },
      error: null,
    });
  }

  return json(res, 404, { status: 'error', error: 'not found' });
});

server.listen(PORT, HOST, () => {
  const addr = server.address();
  const port = typeof addr === 'object' && addr ? addr.port : PORT;
  process.stdout.write(`AIDJOBS_STUB_READY port=${port}\n`);
});

function shutdown() {
  server.close(() => process.exit(0));
}
process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);
