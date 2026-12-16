/**
 * @jest-environment node
 *
 * T8-02: next.config always emits nosniff, frame-ancestors, Referrer-Policy, Permissions-Policy.
 */
const { SECURITY_HEADERS } = require('../site/securityHeaders');
const nextConfig = require('../../next.config.js');

describe('security headers (T8-02)', () => {
  const expected = {
    'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'strict-origin-when-cross-origin',
    'Permissions-Policy':
      'camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()',
    'Content-Security-Policy': "frame-ancestors 'none'",
  };

  it('exports the four baseline header values', () => {
    const map = Object.fromEntries(
      SECURITY_HEADERS.map((h: { key: string; value: string }) => [h.key, h.value]),
    );
    expect(map).toEqual(expected);
  });

  it('always includes the security headers when SITE_INDEXABLE is true (no global noindex)', async () => {
    const prev = process.env.NEXT_PUBLIC_SITE_INDEXABLE;
    process.env.NEXT_PUBLIC_SITE_INDEXABLE = 'true';
    try {
      const rules = await nextConfig.headers();
      expect(rules).toHaveLength(1);
      const map = Object.fromEntries(rules[0].headers.map((h: { key: string; value: string }) => [h.key, h.value]));
      expect(map).toMatchObject(expected);
      expect(map['X-Robots-Tag']).toBeUndefined();
    } finally {
      if (prev === undefined) delete process.env.NEXT_PUBLIC_SITE_INDEXABLE;
      else process.env.NEXT_PUBLIC_SITE_INDEXABLE = prev;
    }
  });

  it('keeps X-Robots-Tag noindex when SITE_INDEXABLE is not true', async () => {
    const prev = process.env.NEXT_PUBLIC_SITE_INDEXABLE;
    delete process.env.NEXT_PUBLIC_SITE_INDEXABLE;
    try {
      const rules = await nextConfig.headers();
      const map = Object.fromEntries(rules[0].headers.map((h: { key: string; value: string }) => [h.key, h.value]));
      expect(map).toMatchObject(expected);
      expect(map['X-Robots-Tag']).toBe('noindex, nofollow');
    } finally {
      if (prev === undefined) delete process.env.NEXT_PUBLIC_SITE_INDEXABLE;
      else process.env.NEXT_PUBLIC_SITE_INDEXABLE = prev;
    }
  });
});
