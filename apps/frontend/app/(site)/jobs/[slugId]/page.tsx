import type { Metadata } from 'next';
import { notFound, permanentRedirect } from 'next/navigation';
import { cache, type ReactElement } from 'react';
import JobPageView from '@/components/site/JobPageView';
import JsonLdScript from '@/components/site/JsonLdScript';
import { jobPath, parseJobSlugId, slugifyJobTitle } from '@/lib/site/jobPath';
import { buildJobPostingJsonLd } from '@/lib/site/jobPostingJsonLd';
import { factualDescription, loadPublicJob } from '@/lib/site/loadPublicJob';
import { backendOrigin } from '@/lib/site/loadJobs';
import { omitCachedLastSeenAt } from '@/lib/site/omitCachedLastSeen';
import { SITE_INDEXABLE } from '@/lib/site/siteUrl';

export const revalidate = 21600;
export const maxDuration = 60;

/** Empty list: ISR on demand for unknown jobs (T6-05). See landingRoute.generateEmptyStaticParams. */
export function generateStaticParams(): Array<{ slugId: string }> {
  return [];
}

type PageProps = { params: Promise<{ slugId: string }> };

/**
 * A job past its closed grace answers HTTP 404, not 410. Next.js 16 accepts only 404, 403 and 401
 * from a page (`http-access-fallback`); a hand-built 410 digest is unrecognised and the page
 * answered 500 instead. Search engines treat 404 and 410 alike for removal. The page is already
 * `noindex` through `generateMetadata`. A true 410 needs a route handler or the proxy layer.
 */

const loadForParams = cache(async (slugId: string) => {
  const parsed = parseJobSlugId(slugId);
  if (!parsed) return { parsed: null as null, result: null as null };
  const result = await loadPublicJob(parsed.id, {
    origin: backendOrigin(),
    timeoutMs: process.env.NEXT_PHASE === 'phase-production-build' ? 40_000 : 20_000,
  });
  return { parsed, result };
});

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { slugId } = await params;
  const { parsed, result } = await loadForParams(slugId);
  if (!parsed || !result || result.kind === 'missing') {
    return {
      title: 'Job | AidJobs',
      robots: { index: false, follow: false },
    };
  }
  if (result.kind === 'gone') {
    return {
      title: 'Job gone | AidJobs',
      robots: { index: false, follow: false, nocache: true },
    };
  }
  // Backend failure must throw (T6-02): soft metadata would pair with a cached error page.
  if (result.kind !== 'ok') {
    throw new Error(result.message);
  }
  const { job, lifecycle } = result;
  const title = `${job.title} at ${job.org} | AidJobs`;
  const description = job.description?.trim() || factualDescription(job);
  const canonical = jobPath(job.title, job.id);
  const indexable = SITE_INDEXABLE && lifecycle === 'open';
  return {
    title,
    description: description.slice(0, 300),
    alternates: { canonical },
    openGraph: {
      type: 'article',
      siteName: 'AidJobs',
      title,
      description: description.slice(0, 300),
      url: canonical,
    },
    twitter: { card: 'summary', title, description: description.slice(0, 200) },
    robots: indexable
      ? { index: true, follow: true }
      : { index: false, follow: true, nocache: true },
  };
}

export default async function JobPage({ params }: PageProps): Promise<ReactElement> {
  const { slugId } = await params;
  const { parsed, result } = await loadForParams(slugId);

  if (!parsed) notFound();
  if (!result || result.kind === 'missing' || result.kind === 'gone') notFound();
  if (result.kind === 'error') {
    throw new Error(result.message);
  }

  const expectedSlug = slugifyJobTitle(result.job.title);
  if (parsed.slug !== expectedSlug) {
    permanentRedirect(jobPath(result.job.title, result.job.id));
  }

  const cachedJob = omitCachedLastSeenAt(result.job);
  const jsonLd =
    result.lifecycle === 'open' ? buildJobPostingJsonLd(result.job) : null;

  return (
    <>
      {jsonLd && <JsonLdScript data={jsonLd} />}
      <div className="absolute inset-0 min-h-0 overflow-hidden overscroll-contain">
        <JobPageView job={cachedJob} lifecycle={result.lifecycle} />
      </div>
    </>
  );
}
