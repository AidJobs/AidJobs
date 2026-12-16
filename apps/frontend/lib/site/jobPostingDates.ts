import type { PublicJob } from './loadPublicJob';

/** Fields the date rules read from the public job payload. */
export type JobPostingDateFields = Pick<
  PublicJob,
  'posted_on' | 'first_seen_at' | 'date_posted' | 'valid_through' | 'deadline' | 'working_end_at'
>;

/**
 * D-7 / T2-20 markup gate: first_seen_at must be a non-empty string in the mapped
 * PublicJob. Until the migration is applied the API omits or nulls it; fail closed
 * (never treat created_at / API date_posted alone as first seen).
 */
export function isD7MarkupReady(job: Pick<PublicJob, 'first_seen_at'>): boolean {
  return typeof job.first_seen_at === 'string' && job.first_seen_at.trim().length > 0;
}

function calendarDay(value: string | null | undefined): string | null {
  const t = typeof value === 'string' ? value.trim() : '';
  if (!t) return null;
  const day = t.slice(0, 10);
  return /^\d{4}-\d{2}-\d{2}$/.test(day) ? day : null;
}

export type VisiblePostingDate =
  | { kind: 'posted', iso: string }
  | { kind: 'first_seen', iso: string };

export type JobPostingDates = {
  /** Visible "Posted ..." / "First seen ..." line; null = do not show. */
  visiblePosting: VisiblePostingDate | null;
  /** ISO calendar day for JobPosting datePosted; null = omit JobPosting for date reasons. */
  datePosted: string | null;
  /** ISO calendar day for JobPosting validThrough; null = omit validThrough. */
  validThroughDate: string | null;
  /** True when validThroughDate is our working end (no employer deadline). */
  validThroughFromWorkingEnd: boolean;
};

/**
 * Shared date rules for the job leaf and JobPosting JSON-LD (T2-20).
 *
 * - posted_on set -> "Posted ..."; datePosted = posted_on; validThrough = deadline, else
 *   (if D7 ready) valid_through.
 * - no posted_on, D7 ready -> "First seen ..." from date_posted; datePosted = date_posted;
 *   validThrough = deadline or valid_through (working end).
 * - no posted_on, D7 not ready -> no first-seen line; do not use API date_posted /
 *   created_at as datePosted (omit JobPosting when that would be the only source).
 */
export function resolveJobPostingDates(job: JobPostingDateFields): JobPostingDates {
  const d7 = isD7MarkupReady(job);
  const postedOn = calendarDay(job.posted_on);
  const deadline = calendarDay(job.deadline);
  const datePostedApi = calendarDay(job.date_posted);
  const validThroughApi = calendarDay(job.valid_through);
  const workingEnd = calendarDay(job.working_end_at);

  let visiblePosting: VisiblePostingDate | null = null;
  let datePosted: string | null = null;

  if (postedOn) {
    visiblePosting = { kind: 'posted', iso: postedOn };
    datePosted = postedOn;
  } else if (d7 && datePostedApi) {
    visiblePosting = { kind: 'first_seen', iso: datePostedApi };
    datePosted = datePostedApi;
  }

  let validThroughDate: string | null = null;
  let validThroughFromWorkingEnd = false;

  if (deadline) {
    validThroughDate = deadline;
  } else if (d7) {
    // Prefer the API's valid_through (deadline else working end); fall back to the
    // stored working_end_at day only when the computed field is missing.
    const fromWorking = validThroughApi ?? workingEnd;
    if (fromWorking) {
      validThroughDate = fromWorking;
      validThroughFromWorkingEnd = true;
    }
  }

  return { visiblePosting, datePosted, validThroughDate, validThroughFromWorkingEnd };
}
