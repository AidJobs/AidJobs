import Link from 'next/link';
import type { ReactNode } from 'react';
import AidJobsLogo from '@/components/AidJobsLogo';
import { HOME_PATH } from '@/lib/site/siteUrl';

/** Shared chrome for About / Privacy (UX-27). */
export default function StaticInfoPage({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <div className="aj-landing">
      <header className="aj-landing-top">
        <Link href={HOME_PATH} className="flex items-center gap-2 no-underline" style={{ color: 'var(--text)' }} aria-label="AidJobs home">
          <AidJobsLogo starSize={22} wordmarkSize={17} />
        </Link>
        <nav className="ml-auto flex items-center gap-1" aria-label="Site">
          <Link href="/about" className="aj-nav" style={{ textDecoration: 'none', height: 32, paddingInline: 10 }}>
            About
          </Link>
          <Link href="/privacy" className="aj-nav" style={{ textDecoration: 'none', height: 32, paddingInline: 10 }}>
            Privacy
          </Link>
          <Link href={HOME_PATH} className="aj-nav" style={{ textDecoration: 'none', height: 32, paddingInline: 10 }}>
            Browse roles
          </Link>
        </nav>
      </header>
      <div className="aj-landing-body" style={{ maxWidth: 40 * 16 }}>
        <h1 className="aj-landing-title m-0">{title}</h1>
        <div className="aj-landing-intro" style={{ display: 'grid', gap: 12 }}>
          {children}
        </div>
      </div>
    </div>
  );
}
