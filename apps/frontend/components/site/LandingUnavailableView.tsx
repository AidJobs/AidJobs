import Link from 'next/link';
import { ArrowLeft } from 'lucide-react';
import { HOME_PATH } from '@/lib/site/siteUrl';

/** Calm shell when a UX-25 landing cannot be loaded from the backend. */
export default function LandingUnavailableView({
  kind,
  slug,
}: {
  kind: string;
  slug: string;
}) {
  return (
    <main className="mx-auto flex w-full max-w-3xl flex-col gap-6 px-4 py-8 sm:px-6">
      <p className="m-0">
        <Link
          href={HOME_PATH}
          className="aj-muted inline-flex items-center gap-1.5 text-sm no-underline hover:underline"
        >
          <ArrowLeft size={14} strokeWidth={1.8} aria-hidden />
          All open jobs
        </Link>
      </p>
      <header className="flex flex-col gap-2">
        <h1 className="m-0 text-2xl font-semibold leading-snug tracking-tight sm:text-[1.75rem]">
          This page is temporarily unavailable
        </h1>
        <p className="aj-muted m-0 text-sm leading-relaxed">
          We could not load this landing just now. Open roles are still on the home list — try again
          in a moment, or browse from there.
        </p>
        <p className="aj-faint m-0 text-xs">
          {kind}/{slug}
        </p>
      </header>
      <p className="m-0">
        <Link href={HOME_PATH} className="aj-ink-btn inline-flex no-underline">
          Browse open jobs
        </Link>
      </p>
    </main>
  );
}
