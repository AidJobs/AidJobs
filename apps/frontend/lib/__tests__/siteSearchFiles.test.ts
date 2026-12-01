/**
 * @jest-environment node
 */

describe('search engine files', () => {
  afterEach(() => {
    delete process.env.NEXT_PUBLIC_SITE_INDEXABLE;
    jest.resetModules();
  });

  it('blocks every crawler while the site is not indexable', async () => {
    delete process.env.NEXT_PUBLIC_SITE_INDEXABLE;
    jest.resetModules();
    const robots = (await import('../../app/robots')).default;
    expect(robots()).toEqual({
      rules: [{ userAgent: '*', disallow: '/' }],
    });
  });

  it('when indexable, lets crawlers in except Bytespider, skips API and admin, and names the sitemap', async () => {
    process.env.NEXT_PUBLIC_SITE_INDEXABLE = 'true';
    jest.resetModules();
    const robots = (await import('../../app/robots')).default;
    const sitemap = (await import('../../app/sitemap')).default;
    expect(robots()).toEqual({
      rules: [
        { userAgent: 'Bytespider', disallow: '/' },
        { userAgent: '*', allow: '/', disallow: ['/api/', '/admin/'] },
      ],
      sitemap: 'https://aid-jobs-frontend.vercel.app/sitemap.xml',
    });
    expect(sitemap().map((e) => e.url)).toEqual(['https://aid-jobs-frontend.vercel.app/']);
  });
});
