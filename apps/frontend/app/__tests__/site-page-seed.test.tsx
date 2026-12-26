/**
 * @jest-environment node
 *
 * T1-07: home/search page seed path — SitePage with mocked discovery search.
 */
import type { ReactElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { EMPTY_FACTS } from '@/lib/site/facts';
import type { DiscoveryPageResult } from '@/lib/site/discoverySearch';
import type { RawJob } from '@/lib/site/jobs';

const searchDiscoveryPage = jest.fn<Promise<DiscoveryPageResult>, unknown[]>();

jest.mock('@/lib/site/discoverySearch', () => {
  const actual = jest.requireActual('@/lib/site/discoverySearch') as Record<string, unknown>;
  return {
    ...actual,
    searchDiscoveryPage: (...args: unknown[]) => searchDiscoveryPage(...args),
  };
});

jest.mock('@/components/site/PublicSite', () => ({
  __esModule: true,
  default: ({
    hasInitialJobs,
    openCount,
    initialSeed,
    closingFallback,
  }: {
    hasInitialJobs: boolean;
    openCount: number | null;
    initialSeed?: { jobs: RawJob[] } | null;
    closingFallback?: React.ReactNode;
  }) => (
    <div
      data-has-initial-jobs={String(hasInitialJobs)}
      data-open-count={String(openCount)}
      data-seed-jobs={String(initialSeed?.jobs.length ?? 0)}
    >
      {closingFallback}
    </div>
  ),
}));

jest.mock('@/components/site/InitialJobsScript', () => ({
  __esModule: true,
  default: ({ seed }: { seed: { jobs: RawJob[]; total: number } }) => (
    <script
      id="aidjobs-initial-jobs"
      data-job-count={String(seed.jobs.length)}
      data-total={String(seed.total)}
      data-seed={JSON.stringify(seed)}
    />
  ),
}));

jest.mock('@/components/site/InitialJobsClosingSoon', () => ({
  __esModule: true,
  default: () => <aside data-closing-soon="1" />,
}));

import SitePage from '@/app/(site)/page';

function rawJob(id: string): RawJob {
  return {
    id,
    title: 'Program Officer',
    org: 'Example Nonprofit',
    location: 'Washington, DC',
    country_iso: 'US',
    is_remote: false,
    deadline: '2027-06-01',
    apply_url: 'https://example.org/apply',
    last_seen_at: '2026-12-01T12:00:00+00:00',
    org_type: 'nonprofit',
    ein_verified: true,
    facts: { ...EMPTY_FACTS },
  };
}

function okPage(items: RawJob[], total = items.length): DiscoveryPageResult {
  return {
    items,
    total,
    page: 1,
    size: 100,
    source: 'index',
    facets: { country: { US: total } },
    open_count: total,
  };
}

describe('SitePage discovery seed (T1-07)', () => {
  const previousPhase = process.env.NEXT_PHASE;
  const previousNodeEnv = process.env.NODE_ENV;

  beforeEach(() => {
    searchDiscoveryPage.mockReset();
    delete process.env.NEXT_PHASE;
    // Production-like: soft-fail off so seed failure throws.
    Object.defineProperty(process.env, 'NODE_ENV', { value: 'production', configurable: true });
  });

  afterEach(() => {
    if (previousPhase === undefined) delete process.env.NEXT_PHASE;
    else process.env.NEXT_PHASE = previousPhase;
    Object.defineProperty(process.env, 'NODE_ENV', {
      value: previousNodeEnv,
      configurable: true,
    });
  });

  it('renders with seed when discovery search succeeds', async () => {
    const jobs = [rawJob('11111111-1111-4111-8111-111111111111')];
    searchDiscoveryPage
      .mockResolvedValueOnce(okPage(jobs, 42))
      .mockResolvedValueOnce(okPage(jobs, 1));

    const element = (await SitePage()) as ReactElement;
    const html = renderToStaticMarkup(element);
    expect(html).toContain('data-has-initial-jobs="true"');
    expect(html).toContain('data-open-count="42"');
    expect(html).toContain('id="aidjobs-initial-jobs"');
    expect(html).toContain('data-job-count="1"');
    expect(html).toContain('data-total="42"');
    expect(html).toContain('data-seed-jobs="1"');
    expect(html).not.toContain('id="aidjobs-initial-jobs-seo"');
    expect(html).not.toContain('last_seen_at');
    expect(searchDiscoveryPage).toHaveBeenCalledTimes(2);
  });

  it('dates the seed with the backend answer time when known (W-1)', async () => {
    const jobs = [rawJob('11111111-1111-4111-8111-111111111111')];
    const answeredAt = Date.UTC(2026, 11, 27, 4, 30, 0);
    searchDiscoveryPage
      .mockResolvedValueOnce({ ...okPage(jobs, 42), answered_at: answeredAt })
      .mockResolvedValueOnce(okPage(jobs, 1));
    const html = renderToStaticMarkup((await SitePage()) as ReactElement);
    expect(html).toContain(`&quot;generated_at&quot;:${answeredAt}`);

    searchDiscoveryPage
      .mockResolvedValueOnce({ ...okPage(jobs, 42), answered_at: null })
      .mockResolvedValueOnce(okPage(jobs, 1));
    const undated = renderToStaticMarkup((await SitePage()) as ReactElement);
    expect(undated).toContain('id="aidjobs-initial-jobs"');
    expect(undated).not.toContain('generated_at');
  });

  it('throws in production when discovery seed fails (ISR keep-last-good)', async () => {
    searchDiscoveryPage.mockRejectedValue(new Error('search answered 503'));
    await expect(SitePage()).rejects.toThrow(/search answered 503/);
  });

  it('soft-fails during production build without seed', async () => {
    process.env.NEXT_PHASE = 'phase-production-build';
    searchDiscoveryPage.mockRejectedValue(new Error('search answered 503'));
    const warn = jest.spyOn(console, 'warn').mockImplementation(() => undefined);
    const element = (await SitePage()) as ReactElement;
    const html = renderToStaticMarkup(element);
    expect(html).toContain('data-has-initial-jobs="false"');
    expect(html).not.toContain('id="aidjobs-initial-jobs"');
    expect(warn).toHaveBeenCalled();
    warn.mockRestore();
  });
});
