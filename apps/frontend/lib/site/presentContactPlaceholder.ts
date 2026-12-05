/** Matches backend `CONTACT_REMOVED` — positive stand-in for stripped recruiter contacts. */
export const CONTACT_AVAILABLE_ON_JOB_LINK = '[contact available on job link]';

/** Older crawls stored this negative marker. */
export const CONTACT_REMOVED_LEGACY = '[contact removed]';

/** Rewrite legacy contact markers so every job reads positively on the public site. */
export function presentContactPlaceholder(text: string): string {
  if (!text.includes(CONTACT_REMOVED_LEGACY)) return text;
  return text.split(CONTACT_REMOVED_LEGACY).join(CONTACT_AVAILABLE_ON_JOB_LINK);
}
