/**
 * @jest-environment node
 */
import { mayIndexHost, CANONICAL_HOST } from '../site/siteUrl';

describe('mayIndexHost', () => {
  it('allows only the canonical host for public paths', () => {
    expect(mayIndexHost(CANONICAL_HOST, '/')).toBe(true);
    expect(mayIndexHost(CANONICAL_HOST, '/jobs/x')).toBe(true);
  });

  it('blocks admin, api, and non-canonical hosts', () => {
    expect(mayIndexHost(CANONICAL_HOST, '/admin')).toBe(false);
    expect(mayIndexHost(CANONICAL_HOST, '/admin/login')).toBe(false);
    expect(mayIndexHost(CANONICAL_HOST, '/api/healthz')).toBe(false);
    expect(mayIndexHost('aid-jobs-frontend.vercel.app', '/')).toBe(false);
    expect(mayIndexHost('aidjobs.co', '/')).toBe(false);
  });
});
