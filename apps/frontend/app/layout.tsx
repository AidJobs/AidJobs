import './globals.css';
import type { Metadata } from 'next';
import { Analytics } from '@vercel/analytics/react';
import { buildSiteSettingsBootScript } from '@/components/site/SiteSettingsScript';
import { SITE_INDEXABLE } from '@/lib/site/siteUrl';

export const metadata: Metadata = {
  title: 'AidJobs',
  description:
    'AidJobs is the AI-driven hiring and talent platform for the nonprofit sector and international development. Discover open roles and hire mission-driven talent.',
  robots: SITE_INDEXABLE ? undefined : { index: false, follow: false },
  // File-based app/icon.svg, app/favicon.ico, and app/apple-icon.png also apply.
  icons: {
    icon: [
      { url: '/brand/favicon.svg', type: 'image/svg+xml' },
      { url: '/brand/icon-32.png', sizes: '32x32', type: 'image/png' },
      { url: '/brand/icon-192.png', sizes: '192x192', type: 'image/png' },
      { url: '/brand/icon-512.png', sizes: '512x512', type: 'image/png' },
    ],
    apple: [{ url: '/brand/apple-touch-icon.png', sizes: '180x180', type: 'image/png' }],
  },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <head>
        {/* Inline FOUC boot for `#aj-root`; must stay outside client React trees (Next 16 / React 19). */}
        <script dangerouslySetInnerHTML={{ __html: buildSiteSettingsBootScript() }} />
      </head>
      <body>
        {children}
        {process.env.VERCEL === '1' && <Analytics />}
      </body>
    </html>
  );
}
