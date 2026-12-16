/** @type {import('next').NextConfig} */

/** Baseline browser security headers (T8-02 / W-71). Full CSP report-only comes later. */
const SECURITY_HEADERS = [
  { key: 'X-Content-Type-Options', value: 'nosniff' },
  { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
  {
    key: 'Permissions-Policy',
    value: 'camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()',
  },
  // Framing only — no script/style CSP yet (nonce / report-only is a later step).
  { key: 'Content-Security-Policy', value: "frame-ancestors 'none'" },
];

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
    return [{ source: '/:path*', headers: [...SECURITY_HEADERS, ...robots] }];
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
    const api = process.env.NEXT_PUBLIC_API_URL;

    if (!api) return [];

    // Normalize backend URL: strip trailing /api so we don't end up with /api/api/... in production
    const backend = api.replace(/\/api$/, '');

    return [
      // Rewrite public API routes (search, healthz, etc.) to backend. These run after the route
      // files, so a path with its own app/api route (such as /api/db/status) never reaches them.
      // Exclude /api/admin/* - those are handled by Next.js API routes in app/api/admin/*
      {
        source: '/api/search/:path*',
        destination: `${backend}/api/search/:path*`,
      },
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
// Exported for unit tests (T8-02).
module.exports.SECURITY_HEADERS = SECURITY_HEADERS;
