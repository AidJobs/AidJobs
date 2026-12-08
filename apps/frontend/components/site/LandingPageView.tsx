import Link from 'next/link';
import { Briefcase, Clock, MapPin } from 'lucide-react';
import AidJobsLogo from '@/components/AidJobsLogo';
import { formatDate } from '@/lib/dates';
import { jobPath } from '@/lib/site/jobPath';
import {
  landingIntro,
  landingTitle,
  type LandingDetail,
  type LandingKind,
} from '@/lib/site/landings';
import { countryName } from '@/lib/site/countries';
import { HOME_PATH, SITE_URL } from '@/lib/site/siteUrl';
import LandingShare from './LandingShare';
import { RecordRecentLanding } from './RecordRecent';

function displayOrg(name: string): string {
  return name.replace(/\s+/g, ' ').trim();
}

function initials(name: string): string {
  const parts = displayOrg(name).split(/\s+/).filter(Boolean);
  if (!parts.length) return '?';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0] ?? ''}${parts[1][0] ?? ''}`.toUpperCase();
}

function OrgMark({ name, size = 28 }: { name: string; size?: number }) {
  return (
    <span
      className="aj-mark shrink-0"
      style={{ width: size, height: size, fontSize: size < 20 ? 8 : 10, borderRadius: size < 20 ? 5 : 7 }}
      aria-hidden
    >
      {initials(name)}
    </span>
  );
}

const KIND_EYEBROW: Record<LandingKind, string> = {
  org: 'Organisation',
  country: 'Country',
  hub: 'Hub',
  sector: 'Sector',
  function: 'Function',
  role: 'Role',
  state: 'State',
};

function headingLabel(landing: LandingDetail): string {
  if (landing.kind === 'country') {
    return countryName(landing.label.toUpperCase()) ?? landing.label.toUpperCase();
  }
  return landing.label;
}

/** Branded, shareable category brief — same family as the job leaf, not a bare list. */
export default function LandingPageView({ landing }: { landing: LandingDetail }) {
  const title = landingTitle(landing.kind, landing.label).replace(/ \| AidJobs$/, '');
  const intro = landingIntro(landing.kind, landing.label, landing.count);
  const countLine = `${landing.count} ${landing.count === 1 ? 'open role' : 'open roles'} · from employers’ own sites`;
  const shareText = `${title} — ${countLine}`;

  return (
    <div className="aj-landing">
      <RecordRecentLanding kind={landing.kind} path={landing.path} label={headingLabel(landing)} />
      <header className="aj-landing-top">
        <Link href={HOME_PATH} className="flex items-center gap-2 no-underline" style={{ color: 'var(--text)' }} aria-label="AidJobs home">
          <AidJobsLogo starSize={22} wordmarkSize={17} />
        </Link>
        <nav className="ml-auto flex items-center gap-1" aria-label="Landing page">
          <Link href="/hubs/un" className="aj-nav" style={{ textDecoration: 'none', height: 32, paddingInline: 10 }}>
            <span>UN</span>
          </Link>
          <Link href="/about" className="aj-nav" style={{ textDecoration: 'none', height: 32, paddingInline: 10 }}>
            <span>About</span>
          </Link>
          <Link href={HOME_PATH} className="aj-nav" style={{ textDecoration: 'none', height: 32, paddingInline: 10 }}>
            <Briefcase size={15} strokeWidth={1.8} aria-hidden />
            <span>All jobs</span>
          </Link>
        </nav>
      </header>

      <div className="aj-landing-body">
        <p className="aj-landing-eyebrow m-0">{KIND_EYEBROW[landing.kind]}</p>
        <h1 className="aj-landing-title m-0">{title}</h1>
        <p className="aj-landing-intro m-0">{intro}</p>
        <p className="aj-landing-count m-0">
          {landing.count} {landing.count === 1 ? 'open role' : 'open roles'}
          {headingLabel(landing) !== landing.label ? ` · ${headingLabel(landing)}` : null}
          <span className="aj-muted"> · from employers’ own sites</span>
        </p>
        {landing.count > landing.jobs.length ? (
          <p className="aj-landing-shown m-0">
            Showing the {landing.jobs.length} most recently seen · {landing.count} open on AidJobs
          </p>
        ) : null}

        <div className="aj-landing-toolbar">
          <LandingShare
            title={`${title} | AidJobs`}
            text={shareText}
            url={`${SITE_URL.replace(/\/$/, '')}${landing.path}`}
          />
          <Link href={HOME_PATH} className="aj-landing-browse">
            Browse on AidJobs
          </Link>
        </div>

        <ul className="aj-landing-list m-0 list-none p-0">
          {landing.jobs.map((job) => {
            const place =
              job.facts.modality ||
              (job.is_remote ? 'Remote' : null) ||
              job.location ||
              (job.country_iso ? countryName(job.country_iso) : null);
            return (
              <li key={job.id}>
                <Link href={jobPath(job.title, job.id)} className="aj-landing-job">
                  <OrgMark name={job.org} size={28} />
                  <span className="aj-landing-job-main min-w-0 flex-1">
                    <span className="aj-landing-job-title">{job.title}</span>
                    <span className="aj-landing-job-meta">
                      <span className="truncate">{displayOrg(job.org)}</span>
                      {place && (
                        <>
                          <span className="aj-faint" aria-hidden>
                            ·
                          </span>
                          <span className="inline-flex min-w-0 items-center gap-1 truncate">
                            <MapPin size={12} strokeWidth={1.8} className="aj-faint shrink-0" aria-hidden />
                            <span className="truncate">{place}</span>
                          </span>
                        </>
                      )}
                      <span className="aj-faint" aria-hidden>
                        ·
                      </span>
                      <span className="inline-flex items-center gap-1 shrink-0">
                        <Clock size={12} strokeWidth={1.8} className="aj-faint" aria-hidden />
                        {job.deadline
                          ? `Closes ${formatDate(job.deadline)}`
                          : job.facts.rolling
                            ? 'Rolling'
                            : 'No deadline'}
                      </span>
                    </span>
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>

        <p className="aj-landing-disclaimer m-0">
          Listed on AidJobs from the employer’s own careers page. Always confirm details on the employer site before you
          apply.
        </p>
      </div>
    </div>
  );
}
