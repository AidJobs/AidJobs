import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import type { ReactElement } from 'react';
import LandingPageView from '@/components/site/LandingPageView';
import LandingUnavailableView from '@/components/site/LandingUnavailableView';
import {
  buildLandingJsonLd,
  landingDescription,
  landingTitle,
  loadLanding,
  type LandingKind,
} from '@/lib/site/landings';
import { backendOrigin } from '@/lib/site/loadJobs';
import { SITE_INDEXABLE, SITE_URL } from '@/lib/site/siteUrl';

type PageProps = { params: Promise<{ slug: string }> };

async function loadFor(kind: LandingKind, slug: string) {
  return loadLanding(kind, slug, {
    origin: backendOrigin(),
    timeoutMs: process.env.NEXT_PHASE === 'phase-production-build' ? 40_000 : 40_000,
  });
}

export function landingGenerateMetadata(kind: LandingKind) {
  return async function generateMetadata({ params }: PageProps): Promise<Metadata> {
    const { slug } = await params;
    const result = await loadFor(kind, slug);
    if (result.kind !== 'ok') {
      return {
        title: 'Temporarily unavailable | AidJobs',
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
        images: [{ url: '/brand/og-image.png', width: 1200, height: 1200, alt: 'aidjobs' }],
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
      return (
        <div className="absolute inset-0 overflow-y-auto overscroll-contain">
          <LandingUnavailableView kind={kind} slug={slug} />
        </div>
      );
    }
    const { landing } = result;
    const jsonLd = buildLandingJsonLd(landing, SITE_URL);
    return (
      <>
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }}
        />
        <div className="absolute inset-0 overflow-y-auto overscroll-contain">
          <LandingPageView landing={landing} />
        </div>
      </>
    );
  };
}
