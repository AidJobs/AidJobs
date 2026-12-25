/** @type {import('next').NextConfig} */
const { SECURITY_HEADERS } = require('./lib/site/securityHeaders');
const {
  assertAmplifyEnv,
  isAmplifyEnv,
  isAmplifyPreviewEnv,
  requirePreviewApiOrigin,
} = require('./lib/site/amplifyPreviewEnv');

// T6-26: fail closed on Amplify (preview and production); stub CI, local dev, and Vercel stay unchanged.
// Amplify Git trigger test 24 December 2026. No visitor-facing change.
// Amplify Git trigger proof after reconnect 25 December 2026. No visitor-facing change.
// Amplify Git trigger proof on aidjobs-frontend-2 25 December 2026. No visitor-facing change.
if (isAmplifyEnv(process.env)) {
  assertAmplifyEnv(process.env);
}

const nextConfig = {
  experimental: {
    agentUpgrade: 'security',
    optimizePackageImports: ['lucide-react'],
  },
  async headers() {
    // When SITE_INDEXABLE is not true, block indexing on every host.
    // When it is true, middleware applies host-scoped X-Robots-Tag (canonical www only).
    const robots =
      process.env.NEXT_PUBLIC_SITE_INDEXABLE === 'true'
        ? []
        : [{ key: 'X-Robots-Tag', value: 'noindex, nofollow' }];
    const rules = [{ source: '/:path*', headers: [...SECURITY_HEADERS, ...robots] }];
    if (isAmplifyEnv()) {
      // Next's generated sitemap children otherwise send max-age=0 without an edge TTL.
      rules.push({
        source: '/sitemap/:id(\\d+).xml',
        headers: [{ key: 'Cache-Control', value: 'public, s-maxage=3600, stale-while-revalidate=86400' }],
      });
    }
    return rules;
  },
  async redirects() {
    return [
      { source: '/v2', destination: '/', permanent: true },
      { source: '/v2/:path*', destination: '/', permanent: true },
      { source: '/saved', destination: '/', permanent: true },
      { source: '/collections', destination: '/', permanent: true },
      { source: '/collections/:slug', destination: '/', permanent: true },
    ];
  },
  async rewrites() {
    // Next `generateSitemaps` serves `/sitemap/[id].xml` only — not `/sitemap.xml`.
    // Keep robots/GSC on `/sitemap.xml` by rewriting to a hand-built index route.
    const rules = [
      {
        source: '/sitemap.xml',
        destination: '/sitemap-index.xml',
      },
    ];

    const api = isAmplifyPreviewEnv() ? requirePreviewApiOrigin() : process.env.NEXT_PUBLIC_API_URL;
    if (!api) return rules;

    // Normalize backend URL: strip trailing /api so we don't end up with /api/api/... in production
    const backend = api.replace(/\/api$/, '');

    return [
      ...rules,
      // Rewrite public API routes to backend. These run after route files, so paths with their
      // own app/api route (db/status, search/* via T6-04 Route Handler) never reach them.
      // Search is NOT rewritten: app/api/search/[...path] injects the edge rate secret.
      // Exclude /api/admin/* - those are handled by Next.js API routes in app/api/admin/*
      {
        source: '/api/healthz',
        destination: `${backend}/api/healthz`,
      },
      {
        source: '/api/capabilities',
        destination: `${backend}/api/capabilities`,
      },
      {
        source: '/api/jobs/:path*',
        destination: `${backend}/api/jobs/:path*`,
      },
      {
        source: '/api/public/:path*',
        destination: `${backend}/api/public/:path*`,
      },
      // Note: /api/admin/* routes are NOT rewritten - they are handled by Next.js API routes
      // in app/api/admin/* which act as proxies to the backend
    ];
  },
};

module.exports = nextConfig;
