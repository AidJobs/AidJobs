/**
 * @jest-environment node
 *
 * T6-23: generateMetadata and the job page share one loadPublicJob result.
 * React cache() does not memoize outside the Next request store, so this test
 * supplies a request-level memo and asserts the page module uses cache().
 */
import type { PublicJob, PublicJobResult } from '@/lib/site/loadPublicJob';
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
  permanentRedirect: jest.fn(() => {
    throw new Error('NEXT_REDIRECT');
  }),
}));

jest.mock('@/components/site/JobPageView', () => ({
  __esModule: true,
  default: () => null,
}));

const loadPublicJob = jest.fn<Promise<PublicJobResult>, unknown[]>();
jest.mock('@/lib/site/loadPublicJob', () => ({
  loadPublicJob: (...args: unknown[]) => loadPublicJob(...args),
  factualDescription: () => 'description',
}));

import JobPage, { generateMetadata } from '@/app/(site)/jobs/[slugId]/page';

const ID = '11111111-1111-4111-8111-111111111111';
const params = Promise.resolve({ slugId: `field-officer-${ID}` });

function okJob(): PublicJob {
  return {
    id: ID,
    title: 'Field Officer',
    org: 'Example Nonprofit',
    location: 'Nairobi',
    country_iso: 'KE',
    is_remote: false,
    locations: ['Nairobi'],
    deadline: '2027-01-01',
    apply_url: 'https://example.org/apply',
    last_seen_at: '2026-12-01T00:00:00+00:00',
    posted_on: '2026-11-01',
    created_at: '2026-11-01T00:00:00+00:00',
    first_seen_at: '2026-11-01T00:00:00+00:00',
    working_end_at: '2027-01-01',
    date_posted: '2026-11-01',
    valid_through: '2027-01-01',
    description: 'A field officer role.',
    contract_type: null,
    work_modality: null,
    salary_range_text: null,
    facts: { ...EMPTY_FACTS },
  };
}

describe('T6-23 shared job load', () => {
  it('generateMetadata and the page share one loadPublicJob result', async () => {
    loadPublicJob.mockResolvedValue({ kind: 'ok', lifecycle: 'open', job: okJob() });
    await generateMetadata({ params });
    await JobPage({ params });
    expect(loadPublicJob).toHaveBeenCalledTimes(1);
  });
});
