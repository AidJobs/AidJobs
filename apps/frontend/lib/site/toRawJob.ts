import type { RawJob } from './jobs';
import { EMPTY_FACTS, parseFacts } from './facts';

/** Wire shape for discovery / search `view=card` items (used by discoverySearch). */
export type SearchCardItem = {
  id?: unknown;
  title?: unknown;
  org_name?: unknown;
  location_raw?: unknown;
  country_iso?: unknown;
  is_remote?: unknown;
  deadline?: unknown;
  apply_url?: unknown;
  last_seen_at?: unknown;
  listed_on?: unknown;
  roster_like?: unknown;
  org_type?: unknown;
  ein_verified?: unknown;
  facts?: unknown;
};

const text = (v: unknown): string | null => (typeof v === 'string' && v.trim() ? v : null);

/**
 * Map a backend search/discovery card into a site `RawJob`.
 * Returns null when required fields (`id`, `title`, `org_name`, `apply_url`) are missing or blank.
 */
export function toRawJob(item: SearchCardItem): RawJob | null {
  const id = text(item.id);
  const title = text(item.title);
  const org = text(item.org_name);
  const applyUrl = text(item.apply_url);
  if (!id || !title || !org || !applyUrl) return null;
  return {
    id,
    title,
    org,
    location: text(item.location_raw),
    country_iso: text(item.country_iso),
    is_remote: item.is_remote === true,
    deadline: text(item.deadline)?.slice(0, 10) ?? null,
    apply_url: applyUrl,
    last_seen_at: text(item.last_seen_at),
    listed_on: text(item.listed_on)?.slice(0, 10) ?? null,
    roster_like: item.roster_like === true,
    // Whitelist: org_type / ein_verified (hubs) + facts; strip every other field.
    org_type: text(item.org_type),
    ein_verified: item.ein_verified === true,
    facts: parseFacts(item.facts) ?? EMPTY_FACTS,
  };
}
