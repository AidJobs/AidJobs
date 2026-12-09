import type { Metadata, Viewport } from 'next';
import { Manrope } from 'next/font/google';
import type { ReactNode } from 'react';
import SiteChrome from '@/components/site/SiteChrome';
import { loadPublicCatalogStats } from '@/lib/site/publicStats';
import { HOME_PATH, SITE_INDEXABLE, SITE_URL } from '@/lib/site/siteUrl';
import '@/components/site/site.css';

const manrope = Manrope({ subsets: ['latin', 'latin-ext'], weight: ['300', '400', '500', '600', '700'], variable: '--font-manrope', display: 'swap' });

const TITLE = 'AI hiring platform for nonprofit jobs | AidJobs';
const DESCRIPTION =
  'AidJobs is the AI-driven hiring and talent platform for the nonprofit sector and international development. Discover open roles and hire mission-driven talent.';
const ORG_DESCRIPTION =
  'AidJobs is the AI-driven hiring and talent platform for the nonprofit sector and organizations across the international development ecosystem.';

export const revalidate = 600;

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: TITLE,
  description: DESCRIPTION,
  alternates: { canonical: HOME_PATH },
  openGraph: {
    type: 'website',
    siteName: 'AidJobs',
    title: TITLE,
    description: DESCRIPTION,
    url: HOME_PATH,
    images: [{ url: '/brand/og-image.png', width: 1200, height: 1200, alt: 'aidjobs' }],
  },
  twitter: {
    card: 'summary_large_image',
    title: TITLE,
    description: DESCRIPTION,
    images: ['/brand/og-image.png'],
  },
  icons: {
    icon: [
      { url: '/brand/favicon.svg', type: 'image/svg+xml' },
      { url: '/brand/icon-32.png', sizes: '32x32', type: 'image/png' },
      { url: '/brand/icon-192.png', sizes: '192x192', type: 'image/png' },
      { url: '/brand/icon-512.png', sizes: '512x512', type: 'image/png' },
    ],
    apple: [{ url: '/brand/apple-touch-icon.png', sizes: '180x180', type: 'image/png' }],
  },
  // Host scoping is enforced by middleware X-Robots-Tag; meta follows SITE_INDEXABLE for the canonical build.
  robots: SITE_INDEXABLE
    ? { index: true, follow: true }
    : { index: false, follow: false, nocache: true },
};

export const viewport: Viewport = {
  width: 'device-width',
  initialScale: 1,
  viewportFit: 'cover',
  interactiveWidget: 'resizes-content',
};

const siteBase = SITE_URL.replace(/\/$/, '');

export default async function SiteLayout({ children }: { children: ReactNode }) {
  const stats = await loadPublicCatalogStats();
  const orgJsonLd: Record<string, unknown> = {
    '@context': 'https://schema.org',
    '@type': 'Organization',
    name: 'AidJobs',
    url: `${siteBase}/`,
    description: ORG_DESCRIPTION,
    logo: `${siteBase}/brand/icon-512.png`,
  };
  if (stats) {
    orgJsonLd.additionalProperty = [
      { '@type': 'PropertyValue', name: 'Open roles', value: stats.openRoles },
      {
        '@type': 'PropertyValue',
        name: 'Organisations with open roles',
        value: stats.organisations,
      },
    ];
  }
  const websiteJsonLd: Record<string, unknown> = {
    '@context': 'https://schema.org',
    '@type': 'WebSite',
    name: 'AidJobs',
    url: `${siteBase}/`,
    description: DESCRIPTION,
  };
  if (stats) {
    websiteJsonLd.additionalProperty = [
      { '@type': 'PropertyValue', name: 'Open roles', value: stats.openRoles },
      {
        '@type': 'PropertyValue',
        name: 'Organisations with open roles',
        value: stats.organisations,
      },
    ];
  }

  return (
    <SiteChrome fontClasses={manrope.variable}>
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(orgJsonLd) }}
      />
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(websiteJsonLd) }}
      />
      {children}
    </SiteChrome>
  );
}
