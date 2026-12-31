import type { PublicJob } from './loadPublicJob';

/** Fields the date rules read from the public job payload. */
export type JobPostingDateFields = Pick<
  PublicJob,
  'posted_on' | 'first_seen_at' | 'date_posted' | 'deadline'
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
  /** The employer's deadline as an ISO calendar day for JobPosting validThrough; null = omit validThrough. */
  validThroughDate: string | null;
};

/**
 * Shared date rules for the job leaf and JobPosting JSON-LD (T2-20).
 *
 * - posted_on set -> "Posted ..."; datePosted = posted_on.
 * - no posted_on, D7 ready -> "First seen ..." from date_posted; datePosted = date_posted.
 * - no posted_on, D7 not ready -> no first-seen line; do not use API date_posted /
 *   created_at as datePosted (omit JobPosting when that would be the only source).
 * - validThrough = the employer's deadline only (owner decision, 30 December 2026).
 *   Read from `deadline` alone. The API's valid_through (the same deadline) and
 *   working_end_at (always null) are never read here.
 */
export function resolveJobPostingDates(job: JobPostingDateFields): JobPostingDates {
  const d7 = isD7MarkupReady(job);
  const postedOn = calendarDay(job.posted_on);
  const datePostedApi = calendarDay(job.date_posted);

  let visiblePosting: VisiblePostingDate | null = null;
  let datePosted: string | null = null;

  if (postedOn) {
    visiblePosting = { kind: 'posted', iso: postedOn };
    datePosted = postedOn;
  } else if (d7 && datePostedApi) {
    visiblePosting = { kind: 'first_seen', iso: datePostedApi };
    datePosted = datePostedApi;
  }

  return { visiblePosting, datePosted, validThroughDate: calendarDay(job.deadline) };
}
