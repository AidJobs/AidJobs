/**
 * @jest-environment node
 */

const JOB_ID = '59622800-1234-5678-9abc-def012345678';

describe('search engine files', () => {
  const previousEnv = process.env.NODE_ENV;
  const previousPhase = process.env.NEXT_PHASE;

  afterEach(() => {
    delete process.env.NEXT_PUBLIC_SITE_INDEXABLE;
    if (previousPhase === undefined) delete process.env.NEXT_PHASE;
    else process.env.NEXT_PHASE = previousPhase;
    // @ts-expect-error test override
    process.env.NODE_ENV = previousEnv;
    jest.resetModules();
    jest.dontMock('../site/loadJobs');
    jest.dontMock('../site/loadSitemapJobs');
    jest.dontMock('../site/sitemapAlert');
    jest.dontMock('../site/landings');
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
    // @ts-expect-error test override
    process.env.NODE_ENV = 'production';
    delete process.env.NEXT_PHASE;
    jest.resetModules();
    jest.doMock('../site/loadJobs', () => ({
      backendOrigin: () => 'http://backend.test',
    }));
    jest.doMock('../site/loadSitemapJobs', () => ({
      loadSitemapJobCount: async () => 1,
      loadSitemapJobsRange: async (id: number) =>
        id === 1
          ? [
              {
                id: JOB_ID,
                title: 'Child Protection Officer',
                last_seen_at: '2026-12-01T12:00:00+00:00',
              },
            ]
          : [],
      sitemapIdList: (n: number) => [{ id: 0 }, ...(n > 0 ? [{ id: 1 }] : [])],
      SITEMAP_FEED_TIMEOUT_MS: 55_000,
    }));
    jest.doMock('../site/sitemapAlert', () => ({
      alertSitemapZeroJobs: async () => null,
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
    const sitemapMod = await import('../../app/sitemap');
    expect(robots()).toEqual({
      rules: [
        { userAgent: 'Bytespider', disallow: '/' },
        { userAgent: '*', allow: '/', disallow: ['/api/', '/admin/'] },
      ],
      sitemap: 'https://aid-jobs-frontend.vercel.app/sitemap.xml',
    });
    const ids = await sitemapMod.generateSitemaps();
    expect(ids).toEqual([{ id: 0 }, { id: 1 }]);
    const { sitemapIndexXml } = await import('../site/sitemapIndexXml');
    const indexXml = sitemapIndexXml(ids, 'https://aid-jobs-frontend.vercel.app');
    expect(indexXml).toContain('<loc>https://aid-jobs-frontend.vercel.app/sitemap/0.xml</loc>');
    expect(indexXml).toContain('<loc>https://aid-jobs-frontend.vercel.app/sitemap/1.xml</loc>');
    const staticEntries = await sitemapMod.default({ id: Promise.resolve('0') });
    expect(staticEntries.map((e) => e.url)).toEqual([
      'https://aid-jobs-frontend.vercel.app/',
      'https://aid-jobs-frontend.vercel.app/about',
      'https://aid-jobs-frontend.vercel.app/privacy',
      'https://aid-jobs-frontend.vercel.app/org/unicef',
    ]);
    const jobEntries = await sitemapMod.default({ id: Promise.resolve('1') });
    expect(jobEntries.map((e) => e.url)).toEqual([
      `https://aid-jobs-frontend.vercel.app/jobs/child-protection-officer-${JOB_ID}`,
    ]);
    expect(jobEntries[0]?.lastModified).toEqual(new Date('2026-12-01T12:00:00+00:00'));
    expect(staticEntries.find((e) => e.url.endsWith('/org/unicef'))?.lastModified).toEqual(
      new Date('2026-12-01T12:00:00+00:00'),
    );
  });

  it('throws in production when open jobs cannot be loaded (keep last good)', async () => {
    process.env.NEXT_PUBLIC_SITE_INDEXABLE = 'true';
    // @ts-expect-error test override
    process.env.NODE_ENV = 'production';
    delete process.env.NEXT_PHASE;
    jest.resetModules();
    jest.doMock('../site/loadJobs', () => ({
      backendOrigin: () => 'http://backend.test',
    }));
    jest.doMock('../site/loadSitemapJobs', () => ({
      loadSitemapJobCount: async () => {
        throw new Error('offline');
      },
      loadSitemapJobsRange: async () => {
        throw new Error('offline');
      },
      sitemapIdList: () => [{ id: 0 }],
      SITEMAP_FEED_TIMEOUT_MS: 55_000,
    }));
    jest.doMock('../site/sitemapAlert', () => ({
      alertSitemapZeroJobs: async () => null,
    }));
    jest.doMock('../site/landings', () => ({
      loadLandingsCatalog: async () => {
        throw new Error('offline');
      },
    }));
    const sitemapMod = await import('../../app/sitemap');
    await expect(sitemapMod.generateSitemaps()).rejects.toThrow(/offline/);
    await expect(sitemapMod.default({ id: Promise.resolve('1') })).rejects.toThrow(/offline/);
  });

  it('alerts and throws in production on ready-zero', async () => {
    process.env.NEXT_PUBLIC_SITE_INDEXABLE = 'true';
    // @ts-expect-error test override
    process.env.NODE_ENV = 'production';
    delete process.env.NEXT_PHASE;
    jest.resetModules();
    const alert = jest.fn(async () => ({ delivery: 'log_only', http_status: null }));
    jest.doMock('../site/loadJobs', () => ({
      backendOrigin: () => 'http://backend.test',
    }));
    jest.doMock('../site/loadSitemapJobs', () => ({
      loadSitemapJobCount: async () => {
        throw new Error('sitemap feed ready with zero open jobs');
      },
      loadSitemapJobsRange: async () => {
        throw new Error('sitemap feed ready with zero open jobs');
      },
      sitemapIdList: () => [{ id: 0 }],
      SITEMAP_FEED_TIMEOUT_MS: 55_000,
    }));
    jest.doMock('../site/sitemapAlert', () => ({
      alertSitemapZeroJobs: alert,
    }));
    jest.doMock('../site/landings', () => ({
      loadLandingsCatalog: async () => ({ indexOn: 5, items: [] }),
    }));
    const sitemapMod = await import('../../app/sitemap');
    await expect(sitemapMod.generateSitemaps()).rejects.toThrow(/ready with zero/);
    expect(alert).toHaveBeenCalledWith(
      expect.objectContaining({ origin: 'http://backend.test', reason: 'ready_zero' }),
    );
  });

  it('soft-fails during production build without jobs (static id 0 only)', async () => {
    process.env.NEXT_PUBLIC_SITE_INDEXABLE = 'true';
    process.env.NEXT_PHASE = 'phase-production-build';
    // @ts-expect-error test override
    process.env.NODE_ENV = 'production';
    jest.resetModules();
    jest.doMock('../site/loadJobs', () => ({
      backendOrigin: () => 'http://backend.test',
    }));
    jest.doMock('../site/loadSitemapJobs', () => ({
      loadSitemapJobCount: async () => {
        throw new Error('offline');
      },
      loadSitemapJobsRange: async () => {
        throw new Error('offline');
      },
      sitemapIdList: () => [{ id: 0 }],
      SITEMAP_FEED_TIMEOUT_MS: 55_000,
    }));
    jest.doMock('../site/sitemapAlert', () => ({
      alertSitemapZeroJobs: async () => null,
    }));
    jest.doMock('../site/landings', () => ({
      loadLandingsCatalog: async () => {
        throw new Error('offline');
      },
    }));
    const warn = jest.spyOn(console, 'warn').mockImplementation(() => {});
    const sitemapMod = await import('../../app/sitemap');
    await expect(sitemapMod.generateSitemaps()).resolves.toEqual([{ id: 0 }]);
    const entries = await sitemapMod.default({ id: Promise.resolve('0') });
    expect(entries.map((e) => e.url)).toEqual([
      'https://aid-jobs-frontend.vercel.app/',
      'https://aid-jobs-frontend.vercel.app/about',
      'https://aid-jobs-frontend.vercel.app/privacy',
    ]);
    warn.mockRestore();
  });
});
