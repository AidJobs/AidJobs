import Link from 'next/link';
import { Briefcase } from 'lucide-react';
import AidJobsLogo from '@/components/AidJobsLogo';
import { HOME_PATH } from '@/lib/site/siteUrl';

/** Calm branded shell when a UX-25 landing cannot be loaded from the backend. */
export default function LandingUnavailableView({
  kind,
  slug,
}: {
  kind: string;
  slug: string;
}) {
  return (
    <div className="aj-landing">
      <header className="aj-landing-top">
        <Link href={HOME_PATH} className="flex items-center gap-2 no-underline" style={{ color: 'var(--text)' }} aria-label="AidJobs home">
          <AidJobsLogo starSize={22} wordmarkSize={17} />
        </Link>
        <nav className="ml-auto flex items-center gap-1" aria-label="Landing page">
          <Link href={HOME_PATH} className="aj-nav" style={{ textDecoration: 'none', height: 32, paddingInline: 10 }}>
            <Briefcase size={15} strokeWidth={1.8} aria-hidden />
            <span>All jobs</span>
          </Link>
        </nav>
      </header>

      <div className="aj-landing-body">
        <h1 className="aj-landing-title m-0">This page is temporarily unavailable</h1>
        <p className="aj-landing-intro m-0">
          We could not load this landing just now. Open roles are still on the home list — try again in a moment, or
          browse from there.
        </p>
        <p className="aj-faint m-0 text-xs">
          {kind}/{slug}
        </p>
        <p className="m-0 pt-2">
          <Link href={HOME_PATH} className="aj-ink-btn inline-flex no-underline">
            Browse open jobs
          </Link>
        </p>
      </div>
    </div>
  );
}
