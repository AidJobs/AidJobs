/**
 * @jest-environment node
 *
 * T6-02 / T6-05: landing pages must answer 200 for a real landing, 404 for a missing one, and
 * throw on a backend failure (never render a 200 "unavailable" page that ISR would cache).
 */
import type { ReactElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { EMPTY_FACTS } from '@/lib/site/facts';
import type { LandingDetail, LandingLoadResult } from '@/lib/site/landings';

const NOT_FOUND = 'NEXT_HTTP_ERROR_FALLBACK;404';

jest.mock('next/navigation', () => ({
  notFound: jest.fn(() => {
    const error = new Error(NOT_FOUND) as Error & { digest?: string };
    error.digest = NOT_FOUND;
    throw error;
  }),
}));

jest.mock('@/components/site/LandingPageView', () => ({
  __esModule: true,
  default: ({ landing }: { landing: LandingDetail }) => (
    <div data-landing={landing.slug} data-job-seen={landing.jobs[0]?.last_seen_at ?? ''}>
      {landing.label}
    </div>
  ),
}));

const loadLanding = jest.fn<Promise<LandingLoadResult>, unknown[]>();
jest.mock('@/lib/site/landings', () => ({
  ...jest.requireActual('@/lib/site/landings'),
  loadLanding: (...args: unknown[]) => loadLanding(...args),
}));

import { LandingPage, landingGenerateMetadata } from '@/lib/site/landingRoute';

function okLanding(): LandingDetail {
  return {
    kind: 'country',
    slug: 'us',
    label: 'United States',
    count: 1,
    org_count: 1,
    indexable: true,
    path: '/country/us',
    last_seen_at: '2026-12-01T12:00:00+00:00',
    jobs: [
      {
        id: '11111111-1111-4111-8111-111111111111',
        title: 'Officer',
        org: 'Example',
        location: 'Washington, DC',
        country_iso: 'US',
        is_remote: false,
        deadline: null,
        apply_url: 'https://example.org/apply',
        last_seen_at: '2026-12-01T12:00:00+00:00',
        facts: { ...EMPTY_FACTS },
      },
    ],
  };
}

const params = Promise.resolve({ slug: 'us' });
const Page = LandingPage('country');
const generateMetadata = landingGenerateMetadata('country');

describe('landing page 200 / 404 / 500 paths (T6-02)', () => {
  beforeEach(() => loadLanding.mockReset());

  it('200: a real landing renders its content', async () => {
    loadLanding.mockResolvedValue({ kind: 'ok', landing: okLanding() });
    const element = (await Page({ params })) as ReactElement;
    const html = renderToStaticMarkup(element);
    expect(html).toContain('United States');
    expect(html).toContain('application/ld+json');
    expect(html).toContain('data-job-seen=""');
    expect(html).not.toContain('2026-12-01T12:00:00+00:00');
    expect(html).not.toMatch(/temporarily unavailable/i);
  });

  it('404: a missing landing answers not found', async () => {
    loadLanding.mockResolvedValue({ kind: 'missing' });
    const error = await Page({ params }).catch((e: unknown) => e as { digest?: string });
    expect((error as { digest?: string }).digest).toBe(NOT_FOUND);
  });

  it('500: a backend failure throws from the page (never a 200 unavailable view)', async () => {
    loadLanding.mockResolvedValue({ kind: 'error', message: 'landing answered 500' });
    await expect(Page({ params })).rejects.toThrow(/landing answered 500/);
  });

  it('500: a backend failure throws from generateMetadata', async () => {
    loadLanding.mockResolvedValue({ kind: 'error', message: 'landing answered 503' });
    await expect(generateMetadata({ params })).rejects.toThrow(/landing answered 503/);
  });

  it('404 metadata: a missing landing stays noindex without throwing', async () => {
    loadLanding.mockResolvedValue({ kind: 'missing' });
    const metadata = await generateMetadata({ params });
    expect(metadata.robots).toMatchObject({ index: false, follow: false });
    expect(metadata.title).toMatch(/Landing/i);
  });

  it('200 metadata: a real landing keeps its title', async () => {
    loadLanding.mockResolvedValue({ kind: 'ok', landing: okLanding() });
    const metadata = await generateMetadata({ params });
    expect(String(metadata.title)).toMatch(/UNITED STATES|United States/);
  });
});
