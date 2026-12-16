import Link from 'next/link';
import { Briefcase } from 'lucide-react';
import AidJobsLogo from '@/components/AidJobsLogo';
import { formatDate } from '@/lib/dates';
import { formatLongDate } from '@/lib/site/jobs';
import { jobPath } from '@/lib/site/jobPath';
import { HOME_PATH, SITE_URL } from '@/lib/site/siteUrl';
import type { PublicJob, PublicJobLifecycle } from '@/lib/site/loadPublicJob';
import { resolveJobPostingDates } from '@/lib/site/jobPostingDates';
import { RecordRecentJob } from './RecordRecent';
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

/** AidJobs shell + panel chrome; left column scrolls, right Apply rail stays. */
export default function JobPageView({
  job,
  lifecycle,
}: {
  job: PublicJob;
  lifecycle: PublicJobLifecycle;
}) {
  const org = displayOrg(job.org);
  const closed = lifecycle === 'closed';
  const hasDescription = Boolean(job.description?.trim());
  const modality = modalityLabel(job);
  const place = job.locations[0] || job.location || modality;
  const f = job.facts;
  const leafHref = jobPath(job.title, job.id);
  const placeLabel = [place, modality && modality !== place ? modality : null].filter(Boolean).join(', ');
  const postingDates = resolveJobPostingDates(job);
  const postingLabel =
    postingDates.visiblePosting?.kind === 'posted'
      ? 'Posted'
      : postingDates.visiblePosting?.kind === 'first_seen'
        ? 'First seen'
        : null;
  const postingDay = postingDates.visiblePosting?.iso ?? null;
  const postingShown =
    postingDay && postingLabel
      ? formatLongDate(postingDay) || formatDate(postingDay)
      : null;
  const workingEndShown =
    postingDates.validThroughFromWorkingEnd && postingDates.validThroughDate
      ? formatLongDate(postingDates.validThroughDate) || formatDate(postingDates.validThroughDate)
      : null;

  const recentRecorder = <RecordRecentJob id={job.id} title={job.title} org={job.org} />;

  const actionsJob = {
    id: job.id,
    title: job.title,
    org: job.org,
    apply_url: job.apply_url,
    deadline: job.deadline,
    rolling: f.rolling,
    placeLabel: placeLabel || null,
  };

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
          ) : workingEndShown ? (
            <span>
              {closed ? 'Closed' : 'Open until'} {workingEndShown}
            </span>
          ) : f.rolling ? (
            <span>Rolling · Open until filled</span>
          ) : (
            <span className="aj-muted">No deadline listed</span>
          )}
        </JobMetaRow>
      }
      extraMeta={
        postingShown && postingLabel ? (
          <JobMetaRow icon="posted">
            <span>
              {postingLabel} {postingShown}
            </span>
          </JobMetaRow>
        ) : undefined
      }
    />
  );

  const chips = (
    <JobFactChips
      facts={job.facts}
      title={job.title}
      modalityLabel={modality}
      showCountryRemoteHint={Boolean(job.country_iso && modality)}
    />
  );

  const actions = (
    <JobActions job={actionsJob} orgLabel={org} shareUrl={leafHref} closed={closed} />
  );

  const reportHref = `mailto:care@aidjobs.co?subject=${encodeURIComponent(
    `Report a problem: ${job.title}`,
  )}&body=${encodeURIComponent(
    `Please describe the problem with this listing.\n\n${SITE_URL.replace(/\/$/, '')}${leafHref}\n`,
  )}`;

  const disclaimer = (
    <p className="aj-muted m-0" style={{ fontSize: 11 }}>
      Listed on AidJobs from the employer’s own careers page. Always confirm details on the employer
      site before you apply.{' '}
      <a href={reportHref} style={{ color: 'inherit' }}>
        Report a problem
      </a>
      .
    </p>
  );

  const description = (
    <JobDescription
      body={job.description}
      missing={!hasDescription}
      applyUrl={job.apply_url}
      orgLabel={org}
    />
  );

  return (
    <div className="flex h-full min-h-0 flex-col">
      {recentRecorder}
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
          <AidJobsLogo starSize={22} wordmarkSize={17} />
        </Link>
        <nav className="ml-auto flex items-center gap-1" aria-label="Job page">
          <a href={reportHref} className="aj-nav" style={{ textDecoration: 'none', height: 32, paddingInline: 10 }}>
            Report
          </a>
          <Link
            href="/about"
            className="aj-nav"
            style={{ textDecoration: 'none', height: 32, paddingInline: 10 }}
          >
            About
          </Link>
          <Link
            href={HOME_PATH}
            className="aj-nav"
            style={{ textDecoration: 'none', height: 32, paddingInline: 10 }}
          >
            <Briefcase size={15} strokeWidth={1.8} aria-hidden />
            <span>All roles</span>
          </Link>
        </nav>
      </header>

      {/* Desktop: only the details column scrolls; Apply rail stays put. */}
      <div className="mx-auto flex min-h-0 w-full max-w-5xl flex-1 flex-col lg:flex-row lg:gap-8">
        <div className="aj-scroll min-h-0 flex-1 px-4 py-4 sm:px-6 sm:py-5">
          <div className="flex min-w-0 flex-col gap-4">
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
            <div className="flex flex-col gap-4 lg:hidden">
              {identity}
              {chips}
              {actions}
            </div>
            <div className="hidden lg:block">{identity}</div>
            <div className="hidden lg:block">{chips}</div>
            {description}
            <div className="lg:hidden">{disclaimer}</div>
          </div>
        </div>

        <aside
          className="hidden w-[280px] shrink-0 flex-col gap-4 border-l px-5 py-5 aj-hair lg:flex"
          style={{ background: 'var(--surface)' }}
        >
          <div className="flex flex-col gap-2">
            <span className="aj-muted truncate">{org}</span>
            <p className="m-0" style={{ fontSize: 15, fontWeight: 650, lineHeight: 1.35 }}>
              {job.title}
            </p>
          </div>
          {actions}
          {disclaimer}
        </aside>
      </div>
    </div>
  );
}
