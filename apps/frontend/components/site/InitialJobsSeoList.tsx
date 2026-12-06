import Link from 'next/link';
import { Clock } from 'lucide-react';
import Flag from './Flag';
import {
  formatDate,
  initials,
  isOpen,
  normaliseJobs,
  recommendedOrder,
  SOON_DAYS,
  utcDay,
  workModalityLabel,
  type Job,
  type RawJob,
} from '@/lib/site/jobs';
import { jobPath } from '@/lib/site/jobPath';
import { INITIAL_JOBS_SEO_LIST_ID } from '@/lib/site/initialJobsSeed';

function displayOrg(name: string): string {
  return name.replace(/\s*\(.*?\)\s*/g, ' ').trim();
}

function SeoPlaceLine({ job }: { job: Job }) {
  const modality = workModalityLabel(job);
  const placeText = job.country ?? job.place;
  return (
    <span className="aj-muted flex min-w-0 items-center gap-1.5">
      <span className="shrink-0">{displayOrg(job.org)}</span>
      {placeText && (
        <>
          <span className="aj-faint">·</span>
          {job.iso ? <Flag iso={job.iso} title={job.country} /> : null}
          <span className="min-w-0 truncate">{placeText}</span>
        </>
      )}
      {modality && (
        <>
          <span className="aj-faint">·</span>
          <span className="shrink-0">{modality}</span>
        </>
      )}
      {job.deadline && (
        <>
          <span className="aj-faint">·</span>
          <span className="shrink-0">
            <Clock size={11} strokeWidth={2} className="inline align-[-2px] mr-0.5" aria-hidden />
            {job.daysLeft === 0 ? 'Closes today' : job.daysLeft !== null && job.daysLeft <= SOON_DAYS ? `${job.daysLeft}d left` : formatDate(job.deadline)}
          </span>
        </>
      )}
    </span>
  );
}

function SeoJobRow({ job }: { job: Job }) {
  const href = jobPath(job.title, job.id);
  const mark = initials(job.org);
  return (
    <div className="aj-row" data-seo-fallback="true">
      <span className="aj-mark" style={{ width: 22, height: 22, fontSize: 10, borderRadius: 7 }} aria-hidden>
        {mark}
      </span>
      <div className="min-w-0 flex-1">
        <div className="line-clamp-2 lg:line-clamp-1" style={{ fontSize: 13, fontWeight: 560, lineHeight: 1.35 }}>
          <Link href={href} style={{ color: 'inherit', textDecoration: 'none' }}>
            {job.title}
          </Link>
        </div>
        <SeoPlaceLine job={job} />
      </div>
    </div>
  );
}

/** Static open-job rows for HTML crawlers; hidden once the client list loads from the JSON seed. */
export default function InitialJobsSeoList({ jobs, serverToday }: { jobs: RawJob[]; serverToday: number }) {
  const open = recommendedOrder(normaliseJobs(jobs, serverToday, utcDay).filter(isOpen));
  if (open.length === 0) return null;
  return (
    <div id={INITIAL_JOBS_SEO_LIST_ID} data-nosnippet>
      {open.map((job) => (
        <SeoJobRow key={job.id} job={job} />
      ))}
    </div>
  );
}