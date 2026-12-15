/**
 * A job past its closed grace must answer an HTTP status Next.js 16 accepts. The page used to throw
 * a hand-built `NEXT_HTTP_ERROR_FALLBACK;410` error, which Next.js does not recognise (it accepts
 * only 404, 403 and 401), so the request answered 500. Reproduced on a production build of 16.4.6
 * before this change: gone -> 500, missing -> 404.
 */
import type { PublicJobResult } from '@/lib/site/loadPublicJob';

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

jest.mock('@/components/site/JobPageView', () => ({ __esModule: true, default: () => null }));

const loadPublicJob = jest.fn<Promise<PublicJobResult>, unknown[]>();
jest.mock('@/lib/site/loadPublicJob', () => ({
  loadPublicJob: (...args: unknown[]) => loadPublicJob(...args),
  factualDescription: () => 'description',
}));

import JobPage, { generateMetadata } from '@/app/(site)/jobs/[slugId]/page';

const ID = '11111111-1111-4111-8111-111111111111';
const params = Promise.resolve({ slugId: `field-officer-${ID}` });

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
});
