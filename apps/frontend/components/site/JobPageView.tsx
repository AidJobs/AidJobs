import Link from 'next/link';
import { Briefcase, Clock, ExternalLink, MapPin, Star } from 'lucide-react';
import { formatDate } from '@/lib/dates';
import { HOME_PATH } from '@/lib/site/siteUrl';
import type { PublicJob, PublicJobLifecycle } from '@/lib/site/loadPublicJob';
import { factualDescription } from '@/lib/site/loadPublicJob';

function displayOrg(name: string): string {
  return name.replace(/\s+/g, ' ').trim();
}

/** Minimal high-value chrome for the SEO job leaf (not the home side menu). */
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
    <div className="flex h-full min-h-0 flex-col">
      <header
        className="flex shrink-0 items-center gap-3 border-b px-4 py-3 sm:px-6 aj-hair"
        style={{ background: 'var(--surface)' }}
      >
        <Link
          href={HOME_PATH}
          className="flex items-center gap-2 no-underline"
          style={{ color: 'var(--text)' }}
          aria-label="AidJobs home"
        >
          <Star size={18} strokeWidth={2} style={{ color: 'var(--sage-7)' }} aria-hidden />
          <span style={{ fontSize: 15, fontWeight: 700, letterSpacing: '-0.01em' }}>aidjobs</span>
        </Link>
        <nav className="ml-auto flex items-center gap-1" aria-label="Job page">
          <Link
            href={HOME_PATH}
            className="aj-nav"
            style={{ textDecoration: 'none', height: 32, paddingInline: 10 }}
          >
            <Briefcase size={15} strokeWidth={1.8} aria-hidden />
            <span>All jobs</span>
          </Link>
        </nav>
      </header>

      <main className="aj-scroll mx-auto flex w-full max-w-3xl flex-1 flex-col gap-6 px-4 py-8 sm:px-6">
        {closed && (
          <div className="aj-muted rounded-md border px-3 py-2 text-sm aj-hair" role="status" style={{ background: 'var(--surface-2)' }}>
            This job has closed. Similar openings may still be available on{' '}
            <Link href={HOME_PATH} className="underline" style={{ color: 'inherit' }}>
              AidJobs
            </Link>
            .
          </div>
        )}

        <header className="flex flex-col gap-3">
          <p className="aj-muted m-0 text-sm">{org}</p>
          <h1 className="aj-display m-0" style={{ fontSize: '1.5rem', fontWeight: 650, lineHeight: 1.3 }}>
            {job.title}
          </h1>
          <div className="aj-muted flex flex-col gap-2 text-sm">
            <div className="flex items-center gap-2">
              <MapPin size={14} strokeWidth={1.8} className="aj-faint shrink-0" aria-hidden />
              <span>{place ?? `Location on the ${org} vacancy page`}</span>
            </div>
            <div className="flex items-center gap-2">
              <Clock size={14} strokeWidth={1.8} className="aj-faint shrink-0" aria-hidden />
              {job.deadline ? (
                <span>
                  {closed ? 'Closed' : 'Closes'} {formatDate(job.deadline)}
                </span>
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
              Apply on {org}
              <ExternalLink size={14} strokeWidth={1.8} aria-hidden />
            </a>
          </p>
        )}

        <p className="aj-muted m-0 text-xs">
          Listed on AidJobs from the employer’s own careers page. Always confirm details on the
          employer site before you apply.
        </p>
      </main>
    </div>
  );
}
