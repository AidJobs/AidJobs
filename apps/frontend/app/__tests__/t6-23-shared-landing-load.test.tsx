/**
 * @jest-environment node
 *
 * T6-23: landing metadata and page share one loadLanding result.
 */
import type { LandingDetail, LandingLoadResult } from '@/lib/site/landings';
import { EMPTY_FACTS } from '@/lib/site/facts';

jest.mock('react', () => {
  const actual = jest.requireActual('react') as typeof import('react');
  return {
    ...actual,
    cache: <T extends (...args: never[]) => unknown>(fn: T): T => {
      const memo = new Map<string, ReturnType<T>>();
      return ((...args: never[]) => {
        const key = JSON.stringify(args);
        const hit = memo.get(key);
        if (hit !== undefined) return hit;
        const value = fn(...args) as ReturnType<T>;
        memo.set(key, value);
        return value;
      }) as T;
    },
  };
});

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

import { LandingPage, landingGenerateMetadata } from '@/lib/site/landingRoute';

const params = Promise.resolve({ slug: 'us' });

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

describe('T6-23 shared landing load', () => {
  it('generateMetadata and the page share one loadLanding result', async () => {
    loadLanding.mockResolvedValue({ kind: 'ok', landing: okLanding() });
    const generateMetadata = landingGenerateMetadata('country');
    const Page = LandingPage('country');
    await generateMetadata({ params });
    await Page({ params });
    expect(loadLanding).toHaveBeenCalledTimes(1);
  });
});
