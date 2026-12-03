import Link from 'next/link';
import { ArrowLeft, Clock, ExternalLink, MapPin } from 'lucide-react';
import { formatDate } from '@/lib/dates';
import { HOME_PATH } from '@/lib/site/siteUrl';
import type { PublicJob, PublicJobLifecycle } from '@/lib/site/loadPublicJob';
import { factualDescription } from '@/lib/site/loadPublicJob';

function displayOrg(name: string): string {
  return name.replace(/\s+/g, ' ').trim();
}

export default function JobPageView({
  job,
  lifecycle,
}: {
  job: PublicJob;
  lifecycle: PublicJobLifecycle;
}) {
  const org = displayOrg(job.org);
  const closed = lifecycle === 'closed';
  const body = job.description?.trim() || factualDescription(job);
  const modality = job.facts.modality || (job.is_remote || job.facts.remote ? 'Remote' : null);
  const place = job.locations[0] || job.location || modality;
  const f = job.facts;
  const chips = [
    ...f.sectors.slice(0, 4),
    f.contract,
    f.grade,
    f.duration,
    f.openTo,
    modality,
    f.language && f.language !== 'English' ? f.language : null,
  ].filter(Boolean) as string[];

  return (
    <main className="mx-auto flex w-full max-w-3xl flex-col gap-6 px-4 py-8 sm:px-6">
      <p className="m-0">
        <Link href={HOME_PATH} className="aj-muted inline-flex items-center gap-1.5 text-sm no-underline hover:underline">
          <ArrowLeft size={14} strokeWidth={1.8} aria-hidden />
          All open jobs
        </Link>
      </p>

      {closed && (
        <div className="aj-muted rounded-md border border-black/10 bg-black/[0.03] px-3 py-2 text-sm" role="status">
          This job has closed. Similar openings may still be available on{' '}
          <Link href={HOME_PATH} className="underline">
            AidJobs
          </Link>
          .
        </div>
      )}

      <header className="flex flex-col gap-3">
        <p className="aj-muted m-0 text-sm">{org}</p>
        <h1 className="m-0 text-2xl font-semibold leading-snug tracking-tight sm:text-[1.75rem]">{job.title}</h1>
        <div className="aj-muted flex flex-col gap-2 text-sm">
          <div className="flex items-center gap-2">
            <MapPin size={14} strokeWidth={1.8} className="aj-faint shrink-0" aria-hidden />
            <span>{place ?? `Location on the ${org} vacancy page`}</span>
          </div>
          <div className="flex items-center gap-2">
            <Clock size={14} strokeWidth={1.8} className="aj-faint shrink-0" aria-hidden />
            {job.deadline ? (
              <span>{closed ? 'Closed' : 'Closes'} {formatDate(job.deadline)}</span>
            ) : f.rolling ? (
              <span>Rolling · Open until filled</span>
            ) : (
              <span>No deadline listed</span>
            )}
          </div>
        </div>
      </header>

      {chips.length > 0 && (
        <ul className="m-0 flex list-none flex-wrap gap-1.5 p-0">
          {chips.map((c) => (
            <li key={c} className="aj-chip">
              {c}
            </li>
          ))}
        </ul>
      )}

      <section className="flex flex-col gap-2">
        <h2 className="m-0 text-sm font-semibold">About this role</h2>
        <div className="whitespace-pre-wrap text-sm leading-relaxed">{body}</div>
      </section>

      {!closed && (
        <p className="m-0">
          <a
            href={job.apply_url}
            target="_blank"
            rel="noopener noreferrer"
            className="aj-ink-btn inline-flex items-center gap-2 no-underline"
          >
            Apply on employer site
            <ExternalLink size={14} strokeWidth={1.8} aria-hidden />
          </a>
        </p>
      )}

      <p className="aj-muted m-0 text-xs">
        Listed on AidJobs from the employer’s own careers page. Always confirm details on the
        employer site before you apply.
      </p>
    </main>
  );
}
