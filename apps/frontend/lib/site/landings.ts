/** UX-25 first landings: catalog loaders, copy, ItemList JSON-LD. */

import { countryName } from './countries';
import { jobPath } from './jobPath';
import { EMPTY_FACTS, parseFacts, type Facts } from './facts';
import {
  isLandingKind,
  pathFor,
  type LandingKind,
} from './landingPaths';
import { edgeRateHeaders } from './edgeRateHeaders';
import { landingNext, sitemapNext } from './catalogueCache';
import { backendOrigin } from './loadJobs';

export type { LandingKind } from './landingPaths';
export {
  HUBS,
  LANDING_KINDS,
  assignOrgSlugs,
  countryLandingSlug,
  isLandingKind,
  orgLandingPath,
  pathFor,
  slugifyLabel,
} from './landingPaths';

export type LandingCatalogItem = {
  kind: LandingKind;
  slug: string;
  label: string;
  count: number;
  /** Distinct organisations with open roles in this landing bucket. */
  org_count: number;
  indexable: boolean;
  path: string;
  last_seen_at?: string | null;
};

/** Global brand line on every landing (landing-page contract). */
export const LANDING_BRAND_LINE =
  'AidJobs — AI hiring platform for nonprofit and international development talent.';

export type LandingJobCard = {
  id: string;
  title: string;
  org: string;
  location: string | null;
  country_iso: string | null;
  is_remote: boolean;
  deadline: string | null;
  apply_url: string;
  last_seen_at?: string | null;
  facts: Facts;
};

export type LandingDetail = LandingCatalogItem & {
  jobs: LandingJobCard[];
};

export type LandingLoadResult =
  | { kind: 'ok'; landing: LandingDetail }
  | { kind: 'missing' }
  | { kind: 'error'; message: string };

type CatalogBody = {
  status?: unknown;
  data?: { items?: unknown; index_on?: unknown } | null;
};

type DetailBody = {
  status?: unknown;
  data?: Record<string, unknown> | null;
};

const text = (v: unknown): string | null => (typeof v === 'string' && v.trim() ? v : null);

export function landingTitle(kind: LandingKind, label: string): string {
  if (kind === 'country') {
    const name = countryName(label.toUpperCase()) ?? label.toUpperCase();
    if (label.toUpperCase() === 'US') {
      return `Nonprofit jobs in the United States | AidJobs`;
    }
    return `Jobs in ${name} | AidJobs`;
  }
  if (kind === 'state') {
    return `Nonprofit jobs in ${label} | AidJobs`;
  }
  if (kind === 'hub' && label === 'Nonprofit') {
    return `Nonprofit jobs | AidJobs`;
  }
  if (kind === 'hub' && label === 'UN') {
    return `UN jobs | AidJobs`;
  }
  if (kind === 'hub' && label === 'Foundation') {
    return `Foundation jobs | AidJobs`;
  }
  if (kind === 'hub' && label === 'Remote nonprofit') {
    return `Remote nonprofit jobs | AidJobs`;
  }
  return `${label} jobs | AidJobs`;
}

/** Kind-aware discover sentence (stats live on their own line). */
export function landingDiscover(kind: LandingKind, label: string): string {
  if (kind === 'org') {
    return `Open roles at ${label}. Search with AI on AidJobs to refine by place, contract, and skills.`;
  }
  if (kind === 'country') {
    const name = countryName(label.toUpperCase()) ?? label.toUpperCase();
    if (label.toUpperCase() === 'US') {
      return 'Discover nonprofit jobs in the United States across charities, foundations, community organisations, international development and UN-system listings where they are US-located.';
    }
    return `Discover nonprofit and international development roles in ${name}.`;
  }
  if (kind === 'state') {
    return `Discover nonprofit jobs with a ${label} location — charities, foundations, community organisations and related mission-driven employers.`;
  }
  if (kind === 'hub') {
    if (label === 'Nonprofit') {
      return 'Discover nonprofit jobs, jobs in charities, foundations, community organisations and international development.';
    }
    if (label === 'UN') {
      return 'Discover UN jobs and United Nations system career listings.';
    }
    if (label === 'Foundation') {
      return 'Discover foundation and philanthropy jobs at grant-making and endowed organisations.';
    }
    if (label === 'Remote nonprofit') {
      return 'Discover remote nonprofit jobs at US-located charities, foundations and mission-driven employers.';
    }
    if (label === 'NGO') {
      return 'Discover NGO jobs across national and international non-governmental organisations.';
    }
    if (label === 'Humanitarian') {
      return 'Discover humanitarian jobs in crisis response, protection and emergency programmes.';
    }
    if (label === 'International development') {
      return 'Discover international development jobs, including programme, policy and partnership roles — and related UN listings where they fit this hub.';
    }
    if (label === 'Charity') {
      return 'Discover charity jobs at organisations whose names or types mark them as charities.';
    }
    return `Discover ${label.toLowerCase()} jobs on AidJobs.`;
  }
  if (kind === 'sector') {
    return `Discover open roles in ${label} across nonprofit and international development employers.`;
  }
  if (kind === 'function') {
    return `Discover roles tagged ${label} from employer job titles.`;
  }
  return `Discover jobs in the ${label} role family.`;
}

/** @deprecated Prefer landingDiscover + LANDING_BRAND_LINE; kept for callers expecting one block. */
export function landingIntro(kind: LandingKind, label: string, _count?: number): string {
  return landingDiscover(kind, label);
}

export function landingDescription(kind: LandingKind, label: string, _count?: number): string {
  return `${LANDING_BRAND_LINE} ${landingDiscover(kind, label)}`;
}

export function landingStatsLine(count: number, orgCount: number): string {
  const roles = count === 1 ? '1 open role' : `${count} open roles`;
  const orgs = orgCount === 1 ? '1 organisation' : `${Math.max(0, orgCount)} organisations`;
  return `${roles} · ${orgs}`;
}

/** Map a landing `_LIST_FIELDS` job card. Exported for T1-08 goldens. */
export function mapLandingJob(item: Record<string, unknown>): LandingJobCard | null {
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
    facts: parseFacts(item.facts) ?? EMPTY_FACTS,
  };
}

/** Map a `catalog_public_view` row. Exported for T1-08 goldens. */
export function mapCatalogItem(raw: Record<string, unknown>): LandingCatalogItem | null {
  const kindRaw = text(raw.kind);
  if (!kindRaw || !isLandingKind(kindRaw)) return null;
  const slug = text(raw.slug);
  const label = text(raw.label);
  if (!slug || !label) return null;
  const path = text(raw.path) ?? pathFor(kindRaw, slug);
  if (typeof raw.count !== 'number' || raw.count < 1) return null;
  const orgCount = typeof raw.org_count === 'number' && raw.org_count >= 0 ? raw.org_count : 0;
  return {
    kind: kindRaw,
    slug,
    label,
    count: raw.count,
    org_count: orgCount,
    indexable: raw.indexable === true,
    path,
    last_seen_at: text(raw.last_seen_at),
  };
}

function timeoutSignal(ms: number): AbortSignal {
  if (typeof AbortSignal.timeout === 'function') return AbortSignal.timeout(ms);
  const controller = new AbortController();
  setTimeout(() => controller.abort(new Error('timed out')), ms);
  return controller.signal;
}

export type LandingLoadOptions = {
  origin?: string;
  timeoutMs?: number;
  fetchImpl?: typeof fetch;
};

export async function loadLandingsCatalog(
  options: LandingLoadOptions = {},
): Promise<{ items: LandingCatalogItem[]; indexOn: number }> {
  const origin = options.origin ?? backendOrigin();
  const timeoutMs = options.timeoutMs ?? 40_000;
  const fetchImpl = options.fetchImpl ?? fetch;
  const catalogServerIsr = fetchImpl === fetch && typeof window === 'undefined';
  const catalogInit: RequestInit & { next?: { revalidate: number; tags: string[] } } = {
    signal: timeoutSignal(timeoutMs),
    headers: await edgeRateHeaders(
      { accept: 'application/json' },
      catalogServerIsr ? { omitClientIp: true } : undefined,
    ),
  };
  // Only the sitemap reads the catalogue list, so it shares the sitemap tag.
  if (fetchImpl === fetch) catalogInit.next = sitemapNext();
  const res = await fetchImpl(`${origin}/api/public/landings`, catalogInit);
  if (!res.ok) throw new Error(`landings catalog answered ${res.status}`);
  const body = (await res.json()) as CatalogBody;
  if (body.status !== 'ok' || !body.data || !Array.isArray(body.data.items)) {
    throw new Error('landings catalog returned no data');
  }
  const items: LandingCatalogItem[] = [];
  for (const row of body.data.items) {
    if (!row || typeof row !== 'object') continue;
    const mapped = mapCatalogItem(row as Record<string, unknown>);
    if (mapped) items.push(mapped);
  }
  const indexOn = typeof body.data.index_on === 'number' ? body.data.index_on : 3;
  return { items, indexOn };
}

export async function loadLanding(
  kind: LandingKind,
  slug: string,
  options: LandingLoadOptions = {},
): Promise<LandingLoadResult> {
  const origin = options.origin ?? backendOrigin();
  const timeoutMs = options.timeoutMs ?? 40_000;
  const fetchImpl = options.fetchImpl ?? fetch;
  try {
    const serverIsr = fetchImpl === fetch && typeof window === 'undefined';
    const init: RequestInit & { next?: { revalidate: number; tags: string[] } } = {
      signal: timeoutSignal(timeoutMs),
      headers: await edgeRateHeaders(
        { accept: 'application/json' },
        serverIsr ? { omitClientIp: true } : undefined,
      ),
    };
    // One tag per landing, so the revalidate hook refreshes only the landings that changed (R-2);
    // mocks omit `next`.
    if (fetchImpl === fetch) init.next = landingNext(kind, slug);
    const res = await fetchImpl(
      `${origin}/api/public/landings/${encodeURIComponent(kind)}/${encodeURIComponent(slug)}`,
      init,
    );
    if (res.status === 404) return { kind: 'missing' };
    if (!res.ok) return { kind: 'error', message: `landing answered ${res.status}` };
    const body = (await res.json()) as DetailBody;
    if (body.status !== 'ok' || !body.data || typeof body.data !== 'object') {
      return { kind: 'error', message: 'landing returned no data' };
    }
    const meta = mapCatalogItem(body.data);
    if (!meta) return { kind: 'error', message: 'landing incomplete' };
    const jobsRaw = Array.isArray(body.data.jobs) ? body.data.jobs : [];
    const jobs: LandingJobCard[] = [];
    for (const row of jobsRaw) {
      if (!row || typeof row !== 'object') continue;
      const job = mapLandingJob(row as Record<string, unknown>);
      if (job) jobs.push(job);
    }
    return { kind: 'ok', landing: { ...meta, jobs } };
  } catch (error) {
    return { kind: 'error', message: error instanceof Error ? error.message : String(error) };
  }
}

/** CollectionPage + ItemList of job URLs (not JobPosting on the landing). */
export function buildLandingJsonLd(landing: LandingDetail, siteUrl: string): object {
  const pageUrl = `${siteUrl}${landing.path}`;
  const elements = landing.jobs.slice(0, 100).map((job, index) => ({
    '@type': 'ListItem',
    position: index + 1,
    url: `${siteUrl}${jobPath(job.title, job.id)}`,
    name: `${job.title} at ${job.org}`,
  }));
  return {
    '@context': 'https://schema.org',
    '@type': 'CollectionPage',
    name: landingTitle(landing.kind, landing.label).replace(/ \| AidJobs$/, ''),
    description: landingDescription(landing.kind, landing.label, landing.count),
    url: pageUrl,
    mainEntity: {
      '@type': 'ItemList',
      numberOfItems: landing.count,
      itemListElement: elements,
    },
  };
}
