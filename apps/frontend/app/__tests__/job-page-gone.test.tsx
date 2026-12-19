/**
 * A job past its closed grace must answer an HTTP status Next.js 16 accepts. The page used to throw
 * a hand-built `NEXT_HTTP_ERROR_FALLBACK;410` error, which Next.js does not recognise (it accepts
 * only 404, 403 and 401), so the request answered 500. Reproduced on a production build of 16.4.6
 * before this change: gone -> 500, missing -> 404.
 *
 * T1-07 also covers the happy-path ok render (mocked JobPageView).
 */
import type { ReactElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { EMPTY_FACTS } from '@/lib/site/facts';
import type { PublicJob, PublicJobResult } from '@/lib/site/loadPublicJob';

const NOT_FOUND = 'NEXT_HTTP_ERROR_FALLBACK;404';

jest.mock('next/navigation', () => ({
  notFound: jest.fn(() => {
    const error = new Error(NOT_FOUND) as Error & { digest?: string };
    error.digest = NOT_FOUND;
    throw error;
  }),
  permanentRedirect: jest.fn(() => {
    throw new Error('NEXT_REDIRECT');
  }),
}));

jest.mock('@/components/site/JobPageView', () => ({
  __esModule: true,
  default: ({ job }: { job: PublicJob }) => (
    <article data-job-id={job.id} data-last-seen={job.last_seen_at ?? ''}>
      {job.title}
    </article>
  ),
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

describe('job page for a gone job', () => {
  beforeEach(() => loadPublicJob.mockReset());

  it('answers not found (404), never a hand-built 410 digest', async () => {
    loadPublicJob.mockResolvedValue({ kind: 'gone' });
    const error = await JobPage({ params }).catch((e: unknown) => e as { digest?: string });
    expect((error as { digest?: string }).digest).toBe(NOT_FOUND);
  });

  it('answers not found (404) for a missing job', async () => {
    loadPublicJob.mockResolvedValue({ kind: 'missing' });
    const error = await JobPage({ params }).catch((e: unknown) => e as { digest?: string });
    expect((error as { digest?: string }).digest).toBe(NOT_FOUND);
  });

  it('keeps the gone page out of the index', async () => {
    loadPublicJob.mockResolvedValue({ kind: 'gone' });
    const metadata = await generateMetadata({ params });
    expect(metadata.robots).toMatchObject({ index: false, follow: false });
  });

  it('throws from the page on a backend failure (T6-02)', async () => {
    loadPublicJob.mockResolvedValue({ kind: 'error', message: 'public job answered 500' });
    await expect(JobPage({ params })).rejects.toThrow(/public job answered 500/);
  });

  it('throws from generateMetadata on a backend failure (T6-02)', async () => {
    loadPublicJob.mockResolvedValue({ kind: 'error', message: 'public job answered 503' });
    await expect(generateMetadata({ params })).rejects.toThrow(/public job answered 503/);
  });

  it('200: an open job renders JobPageView (T1-07)', async () => {
    loadPublicJob.mockResolvedValue({ kind: 'ok', lifecycle: 'open', job: okJob() });
    const element = (await JobPage({ params })) as ReactElement;
    const html = renderToStaticMarkup(element);
    expect(html).toContain(`data-job-id="${ID}"`);
    expect(html).toContain('Field Officer');
    expect(html).toContain('application/ld+json');
    expect(html).toContain('data-last-seen=""');
    expect(html).not.toContain('2026-12-01T00:00:00+00:00');
  });

  it('200 metadata: an open job keeps its title', async () => {
    loadPublicJob.mockResolvedValue({ kind: 'ok', lifecycle: 'open', job: okJob() });
    const metadata = await generateMetadata({ params });
    expect(String(metadata.title)).toMatch(/Field Officer/);
  });
});
