/**
 * @jest-environment node
 *
 * T6-26: LG-1 hook in /country/us server path (`landingRoute.tsx` shared `loadFor()`).
 * Verifies default-off behavior and confirms both `generateMetadata` and `Page`
 * throw before calling `loadLanding` if a later package activates the hook.
 */
import { EMPTY_FACTS } from '@/lib/site/facts';
import type { LandingDetail, LandingLoadResult } from '@/lib/site/landings';

jest.mock('next/navigation', () => ({
  notFound: jest.fn(() => {
    throw new Error('NEXT_HTTP_ERROR_FALLBACK;404');
  }),
}));

jest.mock('@/components/site/LandingPageView', () => ({
  __esModule: true,
  default: () => null,
}));

const loadLanding = jest.fn<Promise<LandingLoadResult>, unknown[]>();
jest.mock('@/lib/site/landings', () => ({
  ...jest.requireActual('@/lib/site/landings'),
  loadLanding: (...args: unknown[]) => loadLanding(...args),
}));

import * as lg1Module from '@/lib/site/previewLg1Hook';
import { LandingPage, landingGenerateMetadata } from '@/lib/site/landingRoute';

function okUsLanding(): LandingDetail {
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
        org: 'Example Nonprofit',
        location: 'Washington, DC',
        country_iso: 'US',
        is_remote: false,
        deadline: '2027-06-01',
        apply_url: 'https://example.org/apply',
        last_seen_at: '2026-12-01T12:00:00+00:00',
        facts: { ...EMPTY_FACTS },
      },
    ],
  };
}

describe('T6-26 LG-1 hook integration in landingRoute.tsx', () => {
  const prevEnv = {
    AIDJOBS_AMPLIFY_PREVIEW: process.env.AIDJOBS_AMPLIFY_PREVIEW,
    NEXT_PUBLIC_API_URL: process.env.NEXT_PUBLIC_API_URL,
  };

  beforeEach(() => {
    loadLanding.mockReset();
    process.env.AIDJOBS_AMPLIFY_PREVIEW = 'true';
    process.env.NEXT_PUBLIC_API_URL = 'https://api.aidjobs.co';
  });

  afterEach(() => {
    jest.restoreAllMocks();
    if (prevEnv.AIDJOBS_AMPLIFY_PREVIEW === undefined) delete process.env.AIDJOBS_AMPLIFY_PREVIEW;
    else process.env.AIDJOBS_AMPLIFY_PREVIEW = prevEnv.AIDJOBS_AMPLIFY_PREVIEW;
    if (prevEnv.NEXT_PUBLIC_API_URL === undefined) delete process.env.NEXT_PUBLIC_API_URL;
    else process.env.NEXT_PUBLIC_API_URL = prevEnv.NEXT_PUBLIC_API_URL;
  });

  it('is off by default: both generateMetadata and Page load /country/us normally on Amplify preview', async () => {
    loadLanding.mockResolvedValue({ kind: 'ok', landing: okUsLanding() });
    const params = Promise.resolve({ slug: 'us' });
    const generateMetadata = landingGenerateMetadata('country');
    const Page = LandingPage('country');

    const metadata = await generateMetadata({ params });
    const element = await Page({ params });

    expect(String(metadata.title)).toMatch(/United States/i);
    expect(element).toBeTruthy();
    expect(loadLanding).toHaveBeenCalled();
  });

  it('runs before the backend fetch in both generateMetadata and Page when active', async () => {
    jest.spyOn(lg1Module, 'maybeThrowPreviewLg1').mockImplementation((kind, slug) => {
      if (kind === 'country' && slug === 'us') {
        throw new Error('T6-26 LG-1 preview fault window active for /country/us');
      }
    });

    const params = Promise.resolve({ slug: 'us' });
    const generateMetadata = landingGenerateMetadata('country');
    const Page = LandingPage('country');

    await expect(generateMetadata({ params })).rejects.toThrow(/LG-1/);
    await expect(Page({ params })).rejects.toThrow(/LG-1/);
    expect(loadLanding).not.toHaveBeenCalled();
  });
});
