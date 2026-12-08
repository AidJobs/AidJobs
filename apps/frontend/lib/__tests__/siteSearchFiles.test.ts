/**
 * @jest-environment node
 */

const JOB_ID = '59622800-1234-5678-9abc-def012345678';

describe('search engine files', () => {
  afterEach(() => {
    delete process.env.NEXT_PUBLIC_SITE_INDEXABLE;
    jest.resetModules();
    jest.dontMock('../site/loadJobs');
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
    jest.doMock('../site/loadJobs', () => ({
      backendOrigin: () => 'http://backend.test',
      loadOpenJobs: async () => [
        {
          id: JOB_ID,
          title: 'Child Protection Officer',
          org: 'UNICEF',
          location: null,
          country_iso: null,
          deadline: null,
          apply_url: 'https://example.org/apply',
          last_seen_at: '2026-12-01T12:00:00+00:00',
        },
      ],
      PAGE_SIZE: 100,
    }));
    jest.doMock('../site/landings', () => ({
      loadLandingsCatalog: async () => ({
        indexOn: 5,
        items: [
          {
            kind: 'org',
            slug: 'unicef',
            label: 'UNICEF',
            count: 12,
            indexable: true,
            path: '/org/unicef',
            last_seen_at: '2026-12-01T12:00:00+00:00',
          },
          {
            kind: 'country',
            slug: 'ke',
            label: 'KE',
            count: 3,
            indexable: false,
            path: '/country/ke',
            last_seen_at: null,
          },
        ],
      }),
    }));
    const robots = (await import('../../app/robots')).default;
    const sitemap = (await import('../../app/sitemap')).default;
    expect(robots()).toEqual({
      rules: [
        { userAgent: 'Bytespider', disallow: '/' },
        { userAgent: '*', allow: '/', disallow: ['/api/', '/admin/'] },
      ],
      sitemap: 'https://aid-jobs-frontend.vercel.app/sitemap.xml',
    });
    const entries = await sitemap();
    expect(entries.map((e) => e.url)).toEqual([
      'https://aid-jobs-frontend.vercel.app/',
      'https://aid-jobs-frontend.vercel.app/about',
      'https://aid-jobs-frontend.vercel.app/privacy',
      `https://aid-jobs-frontend.vercel.app/jobs/child-protection-officer-${JOB_ID}`,
      'https://aid-jobs-frontend.vercel.app/org/unicef',
    ]);
  });

  it('keeps the homepage in the sitemap when open jobs cannot be loaded', async () => {
    process.env.NEXT_PUBLIC_SITE_INDEXABLE = 'true';
    jest.resetModules();
    jest.doMock('../site/loadJobs', () => ({
      backendOrigin: () => 'http://backend.test',
      loadOpenJobs: async () => {
        throw new Error('offline');
      },
      PAGE_SIZE: 100,
    }));
    jest.doMock('../site/landings', () => ({
      loadLandingsCatalog: async () => {
        throw new Error('offline');
      },
    }));
    const warn = jest.spyOn(console, 'warn').mockImplementation(() => {});
    const sitemap = (await import('../../app/sitemap')).default;
    const entries = await sitemap();
    expect(entries.map((e) => e.url)).toEqual([
      'https://aid-jobs-frontend.vercel.app/',
      'https://aid-jobs-frontend.vercel.app/about',
      'https://aid-jobs-frontend.vercel.app/privacy',
    ]);
    warn.mockRestore();
  });
});
