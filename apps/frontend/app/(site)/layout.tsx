import type { Metadata, Viewport } from 'next';
import { Manrope } from 'next/font/google';
import type { ReactNode } from 'react';
import SiteChrome from '@/components/site/SiteChrome';
import { HOME_PATH, SITE_INDEXABLE, SITE_URL } from '@/lib/site/siteUrl';
import '@/components/site/site.css';

const manrope = Manrope({ subsets: ['latin', 'latin-ext'], variable: '--font-manrope', display: 'swap' });

const TITLE = 'NGO, humanitarian and development jobs | AidJobs';
const DESCRIPTION = 'Open NGO, humanitarian and development jobs, read from the employers’ own career sites, with deadlines and a link to apply.';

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

export default function SiteLayout({ children }: { children: ReactNode }) {
  return <SiteChrome fontClasses={manrope.variable}>{children}</SiteChrome>;
}
