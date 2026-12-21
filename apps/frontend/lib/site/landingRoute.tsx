import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { cache, type ReactElement } from 'react';
import JsonLdScript from '@/components/site/JsonLdScript';
import LandingPageView from '@/components/site/LandingPageView';
import {
  buildLandingJsonLd,
  landingDescription,
  landingTitle,
  loadLanding,
  type LandingKind,
} from '@/lib/site/landings';
import { backendOrigin } from '@/lib/site/loadJobs';
import { omitCachedLastSeenAt } from '@/lib/site/omitCachedLastSeen';
import { maybeThrowPreviewLg1 } from '@/lib/site/previewLg1Hook';
import { SITE_INDEXABLE, SITE_URL } from '@/lib/site/siteUrl';

type PageProps = { params: Promise<{ slug: string }> };

/**
 * Empty params so Next treats the dynamic segment as ISR (`revalidate`) instead of forcing every
 * visit to render (T6-05). Unknown slugs still work on demand (`dynamicParams` stays true).
 */
export function generateEmptyStaticParams(): Array<Record<string, string>> {
  return [];
}

const loadFor = cache(async (kind: LandingKind, slug: string) => {
  maybeThrowPreviewLg1(kind, slug);
  return loadLanding(kind, slug, {
    origin: backendOrigin(),
    timeoutMs: process.env.NEXT_PHASE === 'phase-production-build' ? 40_000 : 40_000,
  });
});

export function landingGenerateMetadata(kind: LandingKind) {
  return async function generateMetadata({ params }: PageProps): Promise<Metadata> {
    const { slug } = await params;
    const result = await loadFor(kind, slug);
    // Backend failure must throw (T6-02): a soft "unavailable" 200 would be cached once T6-05 lands.
    if (result.kind === 'error') {
      throw new Error(result.message);
    }
    if (result.kind !== 'ok') {
      return {
        title: 'Landing | AidJobs',
        robots: { index: false, follow: false },
      };
    }
    const { landing } = result;
    const title = landingTitle(landing.kind, landing.label);
    const description = landingDescription(landing.kind, landing.label, landing.count).slice(0, 300);
    const indexable = SITE_INDEXABLE && landing.indexable;
    return {
      title,
      description,
      alternates: { canonical: landing.path },
      openGraph: {
        type: 'website',
        siteName: 'AidJobs',
        title,
        description,
        url: landing.path,
        images: [{ url: '/brand/og-image.png', width: 1200, height: 1200, alt: 'aidjobs.co' }],
      },
      twitter: {
        card: 'summary_large_image',
        title,
        description: description.slice(0, 200),
        images: ['/brand/og-image.png'],
      },
      robots: indexable
        ? { index: true, follow: true }
        : { index: false, follow: true, nocache: true },
    };
  };
}

export function LandingPage(kind: LandingKind) {
  return async function Page({ params }: PageProps): Promise<ReactElement> {
    const { slug } = await params;
    const result = await loadFor(kind, slug);
    if (result.kind === 'missing') notFound();
    if (result.kind === 'error') {
      throw new Error(result.message);
    }
    const { landing } = result;
    const cachedLanding = {
      ...omitCachedLastSeenAt(landing),
      jobs: landing.jobs.map(omitCachedLastSeenAt),
    };
    const jsonLd = buildLandingJsonLd(cachedLanding, SITE_URL);
    return (
      <>
        <JsonLdScript data={jsonLd} />
        <div className="absolute inset-0 overflow-hidden overscroll-contain">
          <LandingPageView landing={cachedLanding} />
        </div>
      </>
    );
  };
}
