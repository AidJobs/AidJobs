import Link from 'next/link';
import { ArrowLeft, Clock, MapPin } from 'lucide-react';
import { formatDate } from '@/lib/dates';
import { jobPath } from '@/lib/site/jobPath';
import {
  landingIntro,
  landingTitle,
  type LandingDetail,
} from '@/lib/site/landings';
import { countryName } from '@/lib/site/countries';
import { HOME_PATH } from '@/lib/site/siteUrl';
import { RecordRecentLanding } from './RecordRecent';

function displayOrg(name: string): string {
  return name.replace(/\s+/g, ' ').trim();
}

function headingLabel(landing: LandingDetail): string {
  if (landing.kind === 'country') {
    return countryName(landing.label.toUpperCase()) ?? landing.label.toUpperCase();
  }
  return landing.label;
}

export default function LandingPageView({ landing }: { landing: LandingDetail }) {
  const title = landingTitle(landing.kind, landing.label).replace(/ \| AidJobs$/, '');
  const intro = landingIntro(landing.kind, landing.label, landing.count);
  const recentLabel =
    landing.kind === 'country'
      ? countryName(landing.label.toUpperCase()) ?? landing.label.toUpperCase()
      : landing.label;

  return (
    <main className="mx-auto flex w-full max-w-3xl flex-col gap-6 px-4 py-8 sm:px-6">
      <RecordRecentLanding kind={landing.kind} path={landing.path} label={recentLabel} />
      <p className="m-0">
        <Link href={HOME_PATH} className="aj-muted inline-flex items-center gap-1.5 text-sm no-underline hover:underline">
          <ArrowLeft size={14} strokeWidth={1.8} aria-hidden />
          All open jobs
        </Link>
      </p>

      <header className="flex flex-col gap-2">
        <p className="aj-muted m-0 text-sm capitalize">{landing.kind === 'hub' ? 'Hub' : landing.kind}</p>
        <h1 className="m-0 text-2xl font-semibold leading-snug tracking-tight sm:text-[1.75rem]">{title}</h1>
        <p className="aj-muted m-0 text-sm leading-relaxed">{intro}</p>
        <p className="m-0 text-sm" style={{ color: 'var(--text)', fontWeight: 650 }}>
          {landing.count} {landing.count === 1 ? 'open role' : 'open roles'}
          {headingLabel(landing) !== landing.label ? ` · ${headingLabel(landing)}` : null}
        </p>
      </header>

      <ul className="m-0 flex list-none flex-col gap-0 p-0">
        {landing.jobs.map((job) => {
          const place =
            job.facts.modality ||
            (job.is_remote ? 'Remote' : null) ||
            job.location ||
            (job.country_iso ? countryName(job.country_iso) : null);
          return (
            <li key={job.id} className="border-t aj-hair">
              <Link
                href={jobPath(job.title, job.id)}
                className="flex flex-col gap-1 py-3 no-underline hover:underline"
                style={{ color: 'var(--text)' }}
              >
                <span className="aj-muted text-sm">{displayOrg(job.org)}</span>
                <span className="font-medium leading-snug">{job.title}</span>
                <span className="aj-muted flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                  {place && (
                    <span className="inline-flex items-center gap-1.5">
                      <MapPin size={13} strokeWidth={1.8} className="aj-faint" aria-hidden />
                      {place}
                    </span>
                  )}
                  <span className="inline-flex items-center gap-1.5">
                    <Clock size={13} strokeWidth={1.8} className="aj-faint" aria-hidden />
                    {job.deadline
                      ? `Closes ${formatDate(job.deadline)}`
                      : job.facts.rolling
                        ? 'Rolling · Open until filled'
                        : 'No deadline listed'}
                  </span>
                </span>
              </Link>
            </li>
          );
        })}
      </ul>
    </main>
  );
}
