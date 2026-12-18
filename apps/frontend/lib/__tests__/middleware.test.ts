/**
 * @jest-environment node
 *
 * T1-07: middleware sets X-Robots-Tag when the host/path must not be indexed.
 */
import { NextRequest } from 'next/server';
import { middleware } from '../../middleware';

function request(host: string, path = '/'): NextRequest {
  return new NextRequest(new URL(path, 'https://example.test'), {
    headers: { host },
  });
}

describe('middleware indexing headers (T1-07)', () => {
  const previous = process.env.NEXT_PUBLIC_SITE_INDEXABLE;

  afterEach(() => {
    if (previous === undefined) delete process.env.NEXT_PUBLIC_SITE_INDEXABLE;
    else process.env.NEXT_PUBLIC_SITE_INDEXABLE = previous;
  });

  it('sets noindex when SITE_INDEXABLE is unset', () => {
    delete process.env.NEXT_PUBLIC_SITE_INDEXABLE;
    const res = middleware(request('www.aidjobs.co', '/'));
    expect(res.headers.get('X-Robots-Tag')).toBe('noindex, nofollow');
  });

  it('sets noindex when SITE_INDEXABLE is false', () => {
    process.env.NEXT_PUBLIC_SITE_INDEXABLE = 'false';
    const res = middleware(request('www.aidjobs.co', '/'));
    expect(res.headers.get('X-Robots-Tag')).toBe('noindex, nofollow');
  });

  it('omits X-Robots-Tag on canonical host when SITE_INDEXABLE is true', () => {
    process.env.NEXT_PUBLIC_SITE_INDEXABLE = 'true';
    const res = middleware(request('www.aidjobs.co', '/'));
    expect(res.headers.get('X-Robots-Tag')).toBeNull();
  });

  it('sets noindex on non-canonical host even when SITE_INDEXABLE is true', () => {
    process.env.NEXT_PUBLIC_SITE_INDEXABLE = 'true';
    const res = middleware(request('aidjobs.vercel.app', '/'));
    expect(res.headers.get('X-Robots-Tag')).toBe('noindex, nofollow');
  });

  it('sets noindex for /admin and /api on the canonical host', () => {
    process.env.NEXT_PUBLIC_SITE_INDEXABLE = 'true';
    expect(middleware(request('www.aidjobs.co', '/admin')).headers.get('X-Robots-Tag')).toBe(
      'noindex, nofollow',
    );
    expect(middleware(request('www.aidjobs.co', '/api/search/query')).headers.get('X-Robots-Tag')).toBe(
      'noindex, nofollow',
    );
  });
});
