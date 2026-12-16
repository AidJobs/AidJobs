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

module.exports = { SECURITY_HEADERS };
