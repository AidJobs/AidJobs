/**
 * Effective crawl schedule helpers mirroring apps/backend/orchestrator.py (W-39 D2, C-8).
 *
 * Backend rules:
 * - crawl_frequency_days of null, <= 0, or 3 (legacy column default) means Auto:
 *   the interval is the time expected for one new job, measured over the last
 *   14 days, clamped to 6 hours up to 3 days with jobs or 14 days without.
 * - Until a source has 3 days of history, Auto uses the org-type default inside
 *   that range: un/ingo = 0.5d (12h), ngo = 1d, private = 5d, academic = 7d,
 *   blank/other = 1d.
 * - Any other positive integer is an explicit custom interval in days, with no
 *   rate and no minimum. It is capped at 3 days while the source has jobs.
 * - "With jobs" means an open job, or a job hidden only by D-7's unread-source
 *   rule that would otherwise be open. Admin-suppressed jobs do not count.
 * - Failure backoff and +/-15% jitter apply to both; Auto stays inside its range
 *   and a capped custom interval stays within 3 days.
 */

export const LEGACY_DEFAULT_FREQ_DAYS = 3;
export const MAX_CUSTOM_FREQ_DAYS = 365;

export const DEFAULT_FREQ_DAYS: Readonly<Record<string, number>> = {
  un: 0.5,
  ingo: 0.5,
  ngo: 1,
  private: 5,
  academic: 7,
};

const ORG_TYPE_LABELS: Readonly<Record<string, string>> = {
  un: 'UN',
  ingo: 'INGO',
  ngo: 'NGO',
  private: 'Private',
  academic: 'Academic',
};

export const ADAPTIVE_SCHEDULE_NOTE =
  'Auto follows how often new jobs appear: every 6 hours to 3 days with jobs, up to 14 days without. Custom keeps its interval, capped at 3 days while the source has jobs. Jobs hidden because a source went unread count as jobs. Failure backoff and ±15% jitter apply to both; for Auto they stay inside that range, and for Custom they stay within the 3-day cap while the source has jobs.';

/** The longest interval for a source with jobs (CADENCE_MAX_DAYS_OPEN). */
export const MAX_DAYS_WITH_JOBS = 3;

export type ScheduleMode = 'auto' | 'custom';

export type EffectiveSchedule = {
  days: number;
  isDefault: boolean;
  orgTypeKey: string | null;
  intervalLabel: string;
  summaryLabel: string;
};

export function usesOrgTypeDefault(
  crawlFrequencyDays: number | null | undefined
): boolean {
  if (
    crawlFrequencyDays === null ||
    crawlFrequencyDays === undefined ||
    !Number.isFinite(crawlFrequencyDays)
  ) {
    return true;
  }
  return crawlFrequencyDays <= 0 || crawlFrequencyDays === LEGACY_DEFAULT_FREQ_DAYS;
}

function hasOwnDefaultOrgType(key: string): boolean {
  return Object.prototype.hasOwnProperty.call(DEFAULT_FREQ_DAYS, key);
}

export function defaultFreqDays(orgType: string | null | undefined): number {
  const key = (orgType ?? '').trim().toLowerCase();
  if (hasOwnDefaultOrgType(key)) {
    return DEFAULT_FREQ_DAYS[key];
  }
  return 1;
}

export function formatInterval(days: number): string {
  if (days < 1) {
    const hours = Math.round(days * 24);
    return hours === 1 ? 'Every 1 hour' : `Every ${hours} hours`;
  }
  if (days === 1) {
    return 'Every 1 day';
  }
  return `Every ${days} days`;
}

export function resolveEffectiveSchedule(
  crawlFrequencyDays: number | null | undefined,
  orgType: string | null | undefined
): EffectiveSchedule {
  const isDefault = usesOrgTypeDefault(crawlFrequencyDays);
  const key = (orgType ?? '').trim().toLowerCase();
  const knownKey = hasOwnDefaultOrgType(key) ? key : null;
  const days = isDefault
    ? defaultFreqDays(orgType)
    : (crawlFrequencyDays as number);
  const intervalLabel = formatInterval(days);
  const qualifier = knownKey ? `${ORG_TYPE_LABELS[knownKey]} default` : 'default';
  const cappedLabel =
    days > MAX_DAYS_WITH_JOBS
      ? `${formatInterval(MAX_DAYS_WITH_JOBS)} with jobs, otherwise ${intervalLabel.toLowerCase()}`
      : intervalLabel;
  const summaryLabel = isDefault
    ? `By new jobs (first 3 days: ${cappedLabel.toLowerCase()}, ${qualifier})`
    : `${cappedLabel} (custom)`;

  return {
    days,
    isDefault,
    orgTypeKey: knownKey,
    intervalLabel,
    summaryLabel,
  };
}

export function scheduleModeFromStored(
  crawlFrequencyDays: unknown
): { mode: ScheduleMode; customDays: string } {
  if (typeof crawlFrequencyDays !== 'number' || !Number.isFinite(crawlFrequencyDays)) {
    return { mode: 'auto', customDays: '' };
  }
  const truncated = Math.trunc(crawlFrequencyDays);
  if (usesOrgTypeDefault(truncated)) {
    return { mode: 'auto', customDays: '' };
  }
  return {
    mode: 'custom',
    customDays: String(truncated),
  };
}

export type SchedulePayloadResult =
  | { ok: true; value: number }
  | { ok: false; error: string };

/**
 * Converts form schedule state into the integer sent as `crawl_frequency_days`.
 *
 * Uses `LEGACY_DEFAULT_FREQ_DAYS` (3) for Auto mode because backend PATCH skips
 * `null` (`if update.crawl_frequency_days is not None`), so sending 3 ensures
 * switching a source from a custom override back to Auto persists cleanly.
 */
export function crawlFrequencyPayload(
  mode: ScheduleMode,
  customDays: string
): SchedulePayloadResult {
  if (mode === 'auto') {
    return { ok: true, value: LEGACY_DEFAULT_FREQ_DAYS };
  }
  const trimmed = customDays.trim();
  if (!/^\d+$/.test(trimmed)) {
    return {
      ok: false,
      error: `Enter a whole number of days between 1 and ${MAX_CUSTOM_FREQ_DAYS}.`,
    };
  }
  const parsed = Number.parseInt(trimmed, 10);
  if (!Number.isSafeInteger(parsed) || parsed < 1 || parsed > MAX_CUSTOM_FREQ_DAYS) {
    return {
      ok: false,
      error: `Enter a whole number of days between 1 and ${MAX_CUSTOM_FREQ_DAYS}.`,
    };
  }
  if (parsed === LEGACY_DEFAULT_FREQ_DAYS) {
    return {
      ok: false,
      error:
        '3 days is reserved by the scheduler for automatic scheduling. Use Auto, or choose another number of days (such as 1 or 2).',
    };
  }
  return { ok: true, value: parsed };
}
