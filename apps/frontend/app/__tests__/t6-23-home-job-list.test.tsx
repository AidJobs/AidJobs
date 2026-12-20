/**
 * T6-23: SSR home HTML contains one crawlable /jobs/… list from the seed.
 */
import { renderToStaticMarkup } from 'react-dom/server';
import { EMPTY_FACTS } from '@/lib/site/facts';
import type { InitialJobsSeed } from '@/lib/site/initialJobsSeed';
import { utcDay } from '@/lib/site/jobs';

jest.mock('next/navigation', () => ({
  useRouter: () => ({ push: jest.fn(), replace: jest.fn(), prefetch: jest.fn() }),
}));

jest.mock('next/dynamic', () => () => {
  const Stub = () => null;
  Stub.displayName = 'DynamicStub';
  return Stub;
});

import PublicSite from '@/components/site/PublicSite';

const ID = '11111111-1111-4111-8111-111111111111';

function seed(): InitialJobsSeed {
  return {
    jobs: [
      {
        id: ID,
        title: 'Program Officer',
        org: 'Example Nonprofit',
        location: 'Washington, DC',
        country_iso: 'US',
        is_remote: false,
        deadline: '2027-06-01',
        apply_url: 'https://example.org/apply',
        facts: { ...EMPTY_FACTS },
      },
    ],
    total: 1,
    open_count: 1,
    facets: { org: { 'Example Nonprofit': 1 } },
  };
}

describe('T6-23 home job list HTML', () => {
  it('SSR PublicSite emits a crawlable /jobs/ href from the seed', () => {
    const html = renderToStaticMarkup(
      <PublicSite
        hasInitialJobs
        openCount={1}
        serverToday={utcDay(Date.UTC(2026, 11, 20))}
        initialSeed={seed()}
      />,
    );
    expect(html).toContain(`href="/jobs/program-officer-${ID}"`);
    expect(html).toContain('Program Officer');
    expect(html).not.toContain('aidjobs-initial-jobs-seo');
    expect(html).not.toContain('data-nosnippet');
  });
});
