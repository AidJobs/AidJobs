import Link from 'next/link';
import { Briefcase, Star } from 'lucide-react';
import { formatDate } from '@/lib/dates';
import { formatLongDate } from '@/lib/site/jobs';
import { HOME_PATH } from '@/lib/site/siteUrl';
import type { PublicJob, PublicJobLifecycle } from '@/lib/site/loadPublicJob';
import { factualDescription } from '@/lib/site/loadPublicJob';
import JobActions from './job/JobActions';
import JobDescription from './job/JobDescription';
import JobFactChips from './job/JobFactChips';
import JobIdentity, { JobMetaRow } from './job/JobIdentity';

function displayOrg(name: string): string {
  return name.replace(/\s+/g, ' ').trim();
}

function modalityLabel(job: PublicJob): string | null {
  return job.facts.modality || (job.is_remote || job.facts.remote ? 'Remote' : null);
}

/** AidJobs shell + panel-matching job chrome; contained scroll; desktop side column. */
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
  const modality = modalityLabel(job);
  const place = job.locations[0] || job.location || modality;
  const f = job.facts;

  const identity = (
    <JobIdentity
      as="h1"
      org={org}
      title={job.title}
      placeRow={
        <JobMetaRow icon="place">
          <span>{place ?? `Location on the ${org} vacancy page`}</span>
        </JobMetaRow>
      }
      deadlineRow={
        <JobMetaRow icon="deadline">
          {job.deadline ? (
            <span>
              {closed ? 'Closed' : 'Closes'} {formatLongDate(job.deadline) || formatDate(job.deadline)}
            </span>
          ) : f.rolling ? (
            <span>Rolling · Open until filled</span>
          ) : (
            <span className="aj-muted">No deadline listed</span>
          )}
        </JobMetaRow>
      }
    />
  );

  const chips = (
    <JobFactChips
      facts={job.facts}
      modalityLabel={modality}
      showCountryRemoteHint={Boolean(job.country_iso && modality)}
    />
  );

  const apply = <JobActions applyUrl={job.apply_url} orgLabel={org} closed={closed} />;

  const disclaimer = (
    <p className="aj-muted m-0" style={{ fontSize: 11 }}>
      Listed on AidJobs from the employer’s own careers page. Always confirm details on the employer
      site before you apply.
    </p>
  );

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

      <div className="aj-scroll min-h-0 flex-1">
        <div className="mx-auto flex w-full max-w-5xl flex-col gap-4 px-4 py-4 sm:px-6 sm:py-5 lg:flex-row lg:items-start lg:gap-8">
          <div className="flex min-w-0 flex-1 flex-col gap-4">
            {closed && (
              <div
                className="aj-muted rounded-md border px-3 py-2 aj-hair"
                role="status"
                style={{ background: 'var(--surface-2)' }}
              >
                This job has closed. Similar openings may still be available on{' '}
                <Link href={HOME_PATH} className="underline" style={{ color: 'inherit' }}>
                  AidJobs
                </Link>
                .
              </div>
            )}
            <div className="lg:hidden flex flex-col gap-4">
              {identity}
              {chips}
              {apply}
            </div>
            <div className="hidden lg:block">{identity}</div>
            <div className="hidden lg:block">{chips}</div>
            <JobDescription body={body} />
            <div className="lg:hidden">{disclaimer}</div>
          </div>

          <aside className="hidden w-[280px] shrink-0 lg:block">
            <div className="sticky top-0 flex flex-col gap-4 pb-4">
              <div className="flex flex-col gap-2">
                <span className="aj-muted truncate">{org}</span>
                <p className="m-0" style={{ fontSize: 15, fontWeight: 650, lineHeight: 1.35 }}>
                  {job.title}
                </p>
              </div>
              {apply}
              {disclaimer}
            </div>
          </aside>
        </div>
      </div>
    </div>
  );
}
