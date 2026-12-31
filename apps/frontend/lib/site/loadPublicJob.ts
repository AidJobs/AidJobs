import { PAGE_REVALIDATE_S } from './catalogueCache';
import { EMPTY_FACTS, parseFacts, type Facts } from './facts';
import { edgeRateHeaders } from './edgeRateHeaders';
import { backendOrigin } from './loadJobs';
import { presentContactPlaceholder } from './presentContactPlaceholder';

export type PublicJobLifecycle = 'open' | 'closed';

export type PublicJob = {
  id: string;
  title: string;
  org: string;
  location: string | null;
  country_iso: string | null;
  is_remote: boolean;
  locations: string[];
  deadline: string | null;
  apply_url: string;
  last_seen_at?: string | null;
  listed_on?: string | null;
  roster_like?: boolean;
  posted_on: string | null;
  created_at: string | null;
  /** Present once D-7 columns are live; gate for first-seen markup (T2-20). */
  first_seen_at: string | null;
  /** Backend working end. Not shown or sent: end dates come from `deadline` only. */
  working_end_at: string | null;
  /** Backend datePosted candidate (posted_on else first_seen / created_at). */
  date_posted: string | null;
  /** The employer's deadline as sent by the backend, else null. Not read: use `deadline`. */
  valid_through: string | null;
  description: string | null;
  contract_type: string | null;
  work_modality: string | null;
  salary_range_text: string | null;
  facts: Facts;
};

export type PublicJobResult =
  | { kind: 'ok'; lifecycle: PublicJobLifecycle; job: PublicJob }
  | { kind: 'gone' }
  | { kind: 'missing' }
  | { kind: 'error'; message: string };

type PublicBody = {
  status?: unknown;
  lifecycle?: unknown;
  data?: Record<string, unknown> | null;
};

const text = (v: unknown): string | null => (typeof v === 'string' && v.trim() ? v : null);

/** Map backend `public_job_payload` fields into a site `PublicJob`. Exported for T1-08 goldens. */
export function mapJob(data: Record<string, unknown>): PublicJob | null {
  const id = text(data.id);
  const title = text(data.title);
  const org = text(data.org_name);
  const applyUrl = text(data.apply_url);
  if (!id || !title || !org || !applyUrl) return null;
  const locations = Array.isArray(data.locations)
    ? data.locations.filter((x): x is string => typeof x === 'string' && Boolean(x.trim()))
    : [];
  return {
    id,
    title,
    org,
    location: text(data.location_raw),
    country_iso: text(data.country_iso),
    is_remote: data.is_remote === true,
    locations,
    deadline: text(data.deadline)?.slice(0, 10) ?? null,
    apply_url: applyUrl,
    last_seen_at: text(data.last_seen_at),
    listed_on: text(data.listed_on)?.slice(0, 10) ?? null,
    roster_like: data.roster_like === true,
    posted_on: text(data.posted_on)?.slice(0, 10) ?? null,
    created_at: text(data.created_at),
    first_seen_at: text(data.first_seen_at),
    working_end_at: text(data.working_end_at)?.slice(0, 10) ?? null,
    date_posted: text(data.date_posted)?.slice(0, 10) ?? null,
    valid_through: text(data.valid_through)?.slice(0, 10) ?? null,
    description: (() => {
      const d = text(data.description);
      return d ? presentContactPlaceholder(d) : null;
    })(),
    contract_type: text(data.contract_type),
    work_modality: text(data.work_modality),
    salary_range_text: text(data.salary_range_text),
    facts: parseFacts(data.facts) ?? EMPTY_FACTS,
  };
}

/** Honest short description when the crawler has not stored a full description. */
export function factualDescription(job: Pick<PublicJob, 'title' | 'org' | 'location' | 'is_remote'>): string {
  const place = job.is_remote ? 'Remote' : job.location?.trim() || null;
  if (place) return `${job.title} at ${job.org} (${place}). Apply on the employer’s vacancy page.`;
  return `${job.title} at ${job.org}. Apply on the employer’s vacancy page.`;
}

export async function loadPublicJob(
  id: string,
  options?: { origin?: string; timeoutMs?: number; fetchImpl?: typeof fetch },
): Promise<PublicJobResult> {
  const origin = options?.origin ?? backendOrigin();
  const timeoutMs = options?.timeoutMs ?? 20_000;
  const fetchImpl = options?.fetchImpl ?? fetch;
  const serverIsr = fetchImpl === fetch && typeof window === 'undefined';
  const signal =
    typeof AbortSignal.timeout === 'function'
      ? AbortSignal.timeout(timeoutMs)
      : undefined;
  try {
    const init: RequestInit & { next?: { revalidate: number } } = {
      signal,
      headers: await edgeRateHeaders(
        { accept: 'application/json' },
        serverIsr ? { omitClientIp: true } : undefined,
      ),
    };
    // Job leaves stay untagged: same 6 h window as the page, never the catalogue tag.
    if (serverIsr) init.next = { revalidate: PAGE_REVALIDATE_S };
    const res = await fetchImpl(`${origin}/api/jobs/${encodeURIComponent(id)}/public`, init);
    if (res.status === 404) return { kind: 'missing' };
    if (res.status === 410) return { kind: 'gone' };
    if (!res.ok) return { kind: 'error', message: `public job answered ${res.status}` };
    const body = (await res.json()) as PublicBody;
    if (body.status !== 'ok') return { kind: 'error', message: 'public job returned no data' };
    if (body.lifecycle === 'gone') return { kind: 'gone' };
    if (body.lifecycle !== 'open' && body.lifecycle !== 'closed') {
      return { kind: 'error', message: 'public job missing lifecycle' };
    }
    if (!body.data || typeof body.data !== 'object') {
      return { kind: 'error', message: 'public job missing data' };
    }
    const job = mapJob(body.data);
    if (!job) return { kind: 'error', message: 'public job incomplete' };
    return { kind: 'ok', lifecycle: body.lifecycle, job };
  } catch (error) {
    return { kind: 'error', message: error instanceof Error ? error.message : String(error) };
  }
}
