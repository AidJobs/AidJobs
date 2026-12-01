import './globals.css';
import type { Metadata } from 'next';
import { Analytics } from '@vercel/analytics/react';
import { SITE_INDEXABLE } from '@/lib/site/siteUrl';

export const metadata: Metadata = {
  title: 'AidJobs',
  description: 'NGO, humanitarian and development jobs',
  robots: SITE_INDEXABLE ? undefined : { index: false, follow: false },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body>
        {children}
        {process.env.VERCEL === '1' && <Analytics />}
      </body>
    </html>
  );
}