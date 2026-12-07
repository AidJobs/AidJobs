import Link from 'next/link';
import { Globe, House, MapPin } from 'lucide-react';
import Flag from './Flag';
import { EMPTY_FACTS } from '@/lib/site/facts';
import {
  formatLongDate,
  initials,
  isOpen,
  normaliseJobs,
  recommendedOrder,
  sortByDeadline,
  SOON_DAYS,
  utcDay,
  workModalityLabel,
  type Job,
  type RawJob,
} from '@/lib/site/jobs';
import { jobPath } from '@/lib/site/jobPath';

function displayOrg(name: string): string {
  return name.replace(/\s*\(.*?\)\s*/g, ' ').trim();
}

function dayLabel(d: number): string {
  if (d === 0) return 'Today';
  if (d === 1) return 'Tomorrow';
  return `In ${d} days`;
}

function scopeFallbackLabel(scope: Job['locationScope']): string {
  if (scope === 'global_roster') return 'Global / Roster';
  if (scope === 'other_places') return 'Other places';
  return 'Country not listed';
}

function ServerPlaceMark({ job }: { job: Job }) {
  const modalityLabel = workModalityLabel(job);
  const placeText =
    job.country ??
    job.place ??
    (job.locationScope === 'global_roster' || job.locationScope === 'other_places' || job.locationScope === 'unlisted'
      ? scopeFallbackLabel(job.locationScope)
      : null);
  const showPlace = placeText && !(modalityLabel && !job.iso && !job.place && job.locationScope === 'unlisted');
  return (
    <span className="inline-flex min-w-0 max-w-full items-center gap-1.5 overflow-hidden">
      {job.iso ? (
        <Flag iso={job.iso} title={job.country} />
      ) : job.locationScope === 'global_roster' ? (
        <Globe size={13} strokeWidth={1.8} className="aj-faint shrink-0" aria-hidden />
      ) : job.locationScope === 'other_places' ? (
        <MapPin size={13} strokeWidth={1.8} className="aj-faint shrink-0" aria-hidden />
      ) : null}
      {showPlace && <span className="min-w-0 truncate">{placeText}</span>}
      {modalityLabel && (
        <>
          {showPlace && <span className="aj-faint shrink-0">·</span>}
          <House size={13} strokeWidth={1.8} className="aj-faint shrink-0" aria-hidden />
          <span className="min-w-0 truncate">{modalityLabel}</span>
        </>
      )}
    </span>
  );
}

function OrgMark({ name, size = 18 }: { name: string; size?: number }) {
  return (
    <span className="aj-mark" style={{ width: size, height: size, fontSize: size < 20 ? 8 : 10, borderRadius: size < 20 ? 5 : 7 }} aria-hidden>
      {initials(name)}
    </span>
  );
}

/** Server-rendered Closing soon panel until the client hydrates job state from the JSON seed. */
export default function InitialJobsClosingSoon({ jobs, serverToday }: { jobs: RawJob[]; serverToday: number }) {
  const open = normaliseJobs(jobs, serverToday, utcDay)
    .filter(isOpen)
    .map((j) => ({ ...j, facts: j.facts ?? EMPTY_FACTS }));
  const soon = sortByDeadline(open.filter((j) => j.daysLeft !== null && j.daysLeft <= SOON_DAYS));
  const firstDay = soon[0]?.deadline ?? null;
  const firstDayJobs = firstDay ? recommendedOrder(soon.filter((j) => j.deadline === firstDay)) : [];

  return (
    <div className="flex min-w-0 flex-col overflow-hidden">
      <div className="flex min-w-0 items-baseline justify-between gap-2 pb-2">
        <h2 className="aj-title min-w-0 truncate" style={{ fontSize: 15, margin: 0 }}>
          Closing in the next {SOON_DAYS} days
        </h2>
        <span className="aj-chip shrink-0" data-tone="sage">
          {soon.length} roles
        </span>
      </div>
      {soon.length === 0 && <p className="aj-muted">No deadlines in the next {SOON_DAYS} days.</p>}
      {firstDay && firstDayJobs.length > 0 && (
        <section aria-label={`${dayLabel(firstDayJobs[0].daysLeft as number)}, ${formatLongDate(firstDay)}`}>
          <div className="sticky top-0 z-10 flex items-center gap-2 py-2" style={{ background: 'var(--surface)' }}>
            <span style={{ fontWeight: 650 }}>{dayLabel(firstDayJobs[0].daysLeft as number)}</span>
            <span className="aj-faint">{formatLongDate(firstDay)}</span>
            <span className="ml-auto aj-chip" data-tone={(firstDayJobs[0].daysLeft as number) <= 3 ? 'red' : 'amber'}>
              {firstDayJobs.length}
            </span>
          </div>
          <div className="flex flex-col gap-0.5 pb-2">
            {firstDayJobs.map((j) => (
              <Link key={j.id} href={jobPath(j.title, j.id)} className="aj-option" style={{ textDecoration: 'none', color: 'inherit' }}>
                <OrgMark name={j.org} size={18} />
                <span className="min-w-0 flex-1 overflow-hidden">
                  <span className="block truncate" style={{ fontWeight: 560 }}>
                    {j.title}
                  </span>
                  <span className="aj-muted flex min-w-0 items-center gap-1.5 overflow-hidden">
                    <span className="min-w-0 shrink truncate">{displayOrg(j.org)}</span>
                    <ServerPlaceMark job={j} />
                  </span>
                </span>
              </Link>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}