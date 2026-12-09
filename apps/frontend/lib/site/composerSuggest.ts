/**
 * UX-32 composer: pure suggestion helpers (no LLM).
 * Catalogues come from open jobs already on the page; empty counts never surface.
 * Multi-filter chips stack as AND across kinds (OR within a kind).
 */

import { countryName } from './countries';
import {
  HUBS,
  isLandingKind,
  orgLandingPath,
  pathFor,
  countryLandingSlug,
  slugifyLabel,
  type LandingKind,
} from './landingPaths';
import { isRemoteModality, WORK_STYLE_REMOTE_LABEL } from './jobs';

export type ComposerJob = {
  id: string;
  title: string;
  org: string;
  iso: string | null;
  org_type?: string | null;
  is_remote?: boolean;
  facts?: {
    contract?: string | null;
    sectors?: string[];
    functions?: string[];
    roles?: string[];
    sector_primary?: Array<{ browse?: string | null }>;
    remote?: boolean;
    modality?: string | null;
  } | null;
};

/** Kinds that become removable composer chips. */
export type ComposerTokenKind = LandingKind | 'contract' | 'work';

/** `@` drill kinds (landing kinds + contract + Remote work style). */
export type AtKind = LandingKind | 'contract' | 'work';

export type SuggestKind = AtKind | 'title';

export type CatalogEntry = {
  kind: SuggestKind;
  key: string;
  label: string;
  count: number;
  href?: string;
};

export type SuggestGroup = {
  id: string;
  title: string;
  items: CatalogEntry[];
};

export type AtParse = {
  kind: AtKind | null;
  rawKind: string;
  filter: string;
  before: string;
};

export type ComposerToken = {
  kind: ComposerTokenKind;
  key: string;
  label: string;
};

export type ComposerPick =
  | { action: 'token'; token: ComposerToken }
  | { action: 'query'; text: string };

const AT_KINDS: AtKind[] = ['org', 'country', 'role', 'hub', 'sector', 'function', 'contract', 'work'];

const GROUP_ORDER: Array<{ id: SuggestKind; title: string }> = [
  { id: 'country', title: 'Countries' },
  { id: 'org', title: 'Organisations' },
  { id: 'role', title: 'Roles' },
  { id: 'function', title: 'Functions' },
  { id: 'sector', title: 'Sectors' },
  { id: 'hub', title: 'Hubs' },
  { id: 'contract', title: 'Contract' },
  { id: 'work', title: 'Work style' },
  { id: 'title', title: 'Title words' },
];

const TITLE_STOP = new Set([
  'a',
  'an',
  'and',
  'as',
  'at',
  'based',
  'for',
  'from',
  'in',
  'of',
  'on',
  'or',
  'the',
  'to',
  'with',
  'within',
]);

const NONPROFIT_RE = /\bnon[\s-]?profit\b|\bnot[\s-]?for[\s-]?profit\b|\bNPO\b/i;
const CHARITY_RE = /\bcharit(?:y|ies)\b/i;
const HUMANITARIAN_RE = /\bhumanitarian\b|\bemergency response\b/i;
const INTL_DEV_RE =
  /\binternational development\b|\bsustainable development\b|\bdevelopment (?:programme|program|cooperation)\b/i;

export function isAtKind(value: string): value is AtKind {
  return (AT_KINDS as readonly string[]).includes(value);
}

/** Match backend `hub_membership` (landings.py). */
export function hubMembership(job: ComposerJob): string[] {
  const ot = (job.org_type || '').trim().toLowerCase();
  const org = job.org || '';
  const title = job.title || '';
  const text = `${org} ${title}`;
  const brows = new Set<string>();
  for (const s of job.facts?.sectors ?? []) if (s) brows.add(s);
  for (const row of job.facts?.sector_primary ?? []) {
    const b = row.browse?.trim();
    if (b) brows.add(b);
  }
  const hubs: string[] = [];
  const add = (slug: string) => {
    if (!hubs.includes(slug)) hubs.push(slug);
  };
  if (ot === 'un') add('un');
  if (ot === 'ngo' || ot === 'ingo') add('ngo');
  if (ot === 'foundation') add('foundation');
  // Nonprofit hub = US-domestic cohort (parity with landings.is_us_domestic_nonprofit).
  const iso = (job.iso || '').trim().toUpperCase();
  const nonprofitClassified =
    ot === 'ngo' ||
    ot === 'ingo' ||
    ot === 'foundation' ||
    ot === 'charity' ||
    NONPROFIT_RE.test(org) ||
    CHARITY_RE.test(org);
  const domestic = iso === 'US' && ot !== 'un' && nonprofitClassified;
  if (domestic) add('nonprofit');
  if (domestic && (job.is_remote || job.facts?.remote)) add('remote-nonprofit');
  if (ot === 'charity' || CHARITY_RE.test(org)) add('charity');
  if (brows.has('Humanitarian') || HUMANITARIAN_RE.test(text)) add('humanitarian');
  if (
    INTL_DEV_RE.test(text) ||
    ((ot === 'ngo' || ot === 'ingo' || ot === 'foundation' || ot === 'un') &&
      brows.size > 0 &&
      !(brows.size === 1 && brows.has('Humanitarian')))
  ) {
    add('international-development');
  }
  return hubs;
}

function bump(map: Map<string, { label: string; count: number }>, key: string, label: string) {
  const cur = map.get(key);
  if (cur) cur.count += 1;
  else map.set(key, { label, count: 1 });
}

function displayOrg(name: string): string {
  return name.replace(/\s*\(.*?\)\s*/g, ' ').trim();
}

const CONTRACT_LABEL: Record<string, string> = {
  Consultancy: 'Consultancies',
  Internship: 'Internships',
  Fellowship: 'Fellowships',
};

/**
 * UX-11 PR 3: build the composer `@` catalogue from discovery facet maps
 * (org / country / sector / role / function / hub / contract / title / work).
 * Prefer this over `buildCatalog(allJobs)` so the home page never dumps every open job.
 */
export function catalogFromFacets(
  facets: Record<string, Record<string, number>>,
  opts?: { orgNamesForPaths?: string[] },
): CatalogEntry[] {
  const orgNames = opts?.orgNamesForPaths ?? Object.keys(facets.org ?? {});
  const hubLabel = new Map(HUBS.map((h) => [h.slug, h.label]));
  const out: CatalogEntry[] = [];

  for (const [key, count] of Object.entries(facets.org ?? {})) {
    if (count <= 0 || !key) continue;
    out.push({
      kind: 'org',
      key,
      label: displayOrg(key),
      count,
      href: orgLandingPath(key, orgNames),
    });
  }
  for (const [key, count] of Object.entries(facets.country ?? {})) {
    if (count <= 0 || !key || key.startsWith('__')) continue;
    out.push({
      kind: 'country',
      key,
      label: countryName(key) ?? key,
      count,
      href: pathFor('country', countryLandingSlug(key)),
    });
  }
  for (const [key, count] of Object.entries(facets.sector ?? {})) {
    if (count <= 0 || !key) continue;
    out.push({
      kind: 'sector',
      key,
      label: key,
      count,
      href: pathFor('sector', slugifyLabel(key)),
    });
  }
  for (const [key, count] of Object.entries(facets.function ?? {})) {
    if (count <= 0 || !key) continue;
    out.push({
      kind: 'function',
      key,
      label: key,
      count,
      href: pathFor('function', slugifyLabel(key)),
    });
  }
  for (const [key, count] of Object.entries(facets.role ?? {})) {
    if (count <= 0 || !key) continue;
    out.push({
      kind: 'role',
      key,
      label: key,
      count,
      href: pathFor('role', slugifyLabel(key)),
    });
  }
  for (const [key, count] of Object.entries(facets.hub ?? {})) {
    if (count <= 0 || !key) continue;
    out.push({
      kind: 'hub',
      key,
      label: hubLabel.get(key) ?? key,
      count,
      href: pathFor('hub', key),
    });
  }
  for (const [key, count] of Object.entries(facets.contract ?? {})) {
    if (count <= 0 || !key || key === '__none') continue;
    out.push({
      kind: 'contract',
      key,
      label: CONTRACT_LABEL[key] ?? key,
      count,
    });
  }
  for (const [key, count] of Object.entries(facets.title ?? {})) {
    if (count <= 0 || !key) continue;
    out.push({ kind: 'title', key: key.toLowerCase(), label: key, count });
  }
  const remoteCount = facets.work?.Remote ?? facets.work?.remote ?? 0;
  if (remoteCount > 0) {
    out.push({
      kind: 'work',
      key: 'Remote',
      label: WORK_STYLE_REMOTE_LABEL,
      count: remoteCount,
    });
  }
  return out;
}

/** Build catalogue entries with counts > 0 only. */
export function buildCatalog(jobs: ComposerJob[]): CatalogEntry[] {
  const orgs = new Map<string, { label: string; count: number }>();
  const countries = new Map<string, { label: string; count: number }>();
  const sectors = new Map<string, { label: string; count: number }>();
  const functions = new Map<string, { label: string; count: number }>();
  const roles = new Map<string, { label: string; count: number }>();
  const hubs = new Map<string, { label: string; count: number }>();
  const contracts = new Map<string, { label: string; count: number }>();
  const titles = new Map<string, { label: string; count: number }>();
  const hubLabel = new Map(HUBS.map((h) => [h.slug, h.label]));
  const allOrgNames = jobs.map((j) => j.org);

  for (const job of jobs) {
    bump(orgs, job.org, displayOrg(job.org));
    if (job.iso) {
      bump(countries, job.iso, countryName(job.iso) ?? job.iso);
    }
    for (const s of job.facts?.sectors ?? []) {
      if (s) bump(sectors, s, s);
    }
    for (const f of job.facts?.functions ?? []) {
      if (f) bump(functions, f, f);
    }
    for (const r of job.facts?.roles ?? []) {
      if (r) bump(roles, r, r);
    }
    for (const slug of hubMembership(job)) {
      bump(hubs, slug, hubLabel.get(slug) ?? slug);
    }
    const contract = job.facts?.contract?.trim();
    if (contract) {
      bump(contracts, contract, CONTRACT_LABEL[contract] ?? contract);
    }
    for (const word of titleWords(job.title)) {
      bump(titles, word.toLowerCase(), word);
    }
  }

  const out: CatalogEntry[] = [];
  for (const [key, { label, count }] of orgs) {
    if (count <= 0) continue;
    out.push({ kind: 'org', key, label, count, href: orgLandingPath(key, allOrgNames) });
  }
  for (const [key, { label, count }] of countries) {
    if (count <= 0) continue;
    out.push({ kind: 'country', key, label, count, href: pathFor('country', countryLandingSlug(key)) });
  }
  for (const [key, { label, count }] of sectors) {
    if (count <= 0) continue;
    out.push({ kind: 'sector', key, label, count, href: pathFor('sector', slugifyLabel(key)) });
  }
  for (const [key, { label, count }] of functions) {
    if (count <= 0) continue;
    out.push({ kind: 'function', key, label, count, href: pathFor('function', slugifyLabel(key)) });
  }
  for (const [key, { label, count }] of roles) {
    if (count <= 0) continue;
    out.push({ kind: 'role', key, label, count, href: pathFor('role', slugifyLabel(key)) });
  }
  for (const [key, { label, count }] of hubs) {
    if (count <= 0) continue;
    out.push({ kind: 'hub', key, label, count, href: pathFor('hub', key) });
  }
  for (const [key, { label, count }] of contracts) {
    if (count <= 0) continue;
    out.push({ kind: 'contract', key, label, count });
  }
  for (const [key, { label, count }] of titles) {
    if (count <= 0) continue;
    out.push({ kind: 'title', key, label, count });
  }
  return out;
}

export function titleWords(title: string): string[] {
  const parts = title.match(/[A-Za-z][A-Za-z&/-]{2,}/g) ?? [];
  const out: string[] = [];
  for (const p of parts) {
    const lower = p.toLowerCase();
    if (TITLE_STOP.has(lower)) continue;
    out.push(p);
  }
  return out;
}

/** Trailing `@` / `@kind` / `@kind filter`; null when the query is not in @ mode. */
export function parseAtQuery(query: string): AtParse | null {
  const bare = query.match(/(^|[\s])@$/);
  if (bare && bare.index !== undefined) {
    const lead = bare[1] ?? '';
    return { kind: null, rawKind: '', filter: '', before: query.slice(0, bare.index + lead.length) };
  }
  const m = query.match(/(^|[\s])@([a-z]+)(?:\s+([\s\S]*))?$/i);
  if (!m || m.index === undefined) return null;
  const lead = m[1] ?? '';
  const rawKind = (m[2] ?? '').toLowerCase();
  const filter = (m[3] ?? '').trim();
  const before = query.slice(0, m.index + lead.length);
  if (isAtKind(rawKind)) {
    return { kind: rawKind, rawKind, filter, before };
  }
  return { kind: null, rawKind, filter: '', before };
}

/**
 * Overlay live facet counts onto an open-set catalogue (committed + hard filters).
 * Keys stay from the unfiltered catalogue; counts reflect the active discovery response.
 */
export function withFacetCounts(
  catalog: CatalogEntry[],
  facets: Record<string, Record<string, number>> | null | undefined,
): CatalogEntry[] {
  if (!facets || Object.keys(facets).length === 0) return catalog;
  return catalog.map((e) => {
    const dim = e.kind === 'title' ? 'title' : e.kind;
    const bucket = facets[dim] ?? {};
    const count = bucket[e.key] ?? 0;
    return count === e.count ? e : { ...e, count };
  });
}

export function filterEntries(entries: CatalogEntry[], needle: string, kind?: SuggestKind | null): CatalogEntry[] {
  const n = needle.trim().toLowerCase();
  return entries
    .filter((e) => {
      if (kind && e.kind !== kind) return false;
      if (e.count <= 0) return false;
      if (!n) return true;
      return e.label.toLowerCase().includes(n) || e.key.toLowerCase().includes(n);
    })
    .sort((a, b) => b.count - a.count || a.label.localeCompare(b.label));
}

const PER_GROUP = 5;
const MAX_GROUPS_SHOWN = 6;

/** Grouped suggestions while typing free text (not `@` mode). */
export function groupSuggestions(entries: CatalogEntry[], query: string): SuggestGroup[] {
  const n = query.trim().toLowerCase();
  if (!n) return [];
  const groups: SuggestGroup[] = [];
  for (const g of GROUP_ORDER) {
    const items = filterEntries(entries, n, g.id).slice(0, PER_GROUP);
    if (items.length === 0) continue;
    groups.push({ id: g.id, title: g.title, items });
    if (groups.length >= MAX_GROUPS_SHOWN) break;
  }
  return groups;
}

/** 3–4 starter chips with live counts only (never empty). */
export function pickStarters(entries: CatalogEntry[], remoteCount: number): CatalogEntry[] {
  const top = (kind: SuggestKind) =>
    entries
      .filter((e) => e.kind === kind && e.count > 0)
      .sort((a, b) => b.count - a.count || a.label.localeCompare(b.label))[0];

  const out: CatalogEntry[] = [];
  const used = new Set<string>();
  const add = (e: CatalogEntry | undefined) => {
    if (!e || e.count <= 0) return;
    const id = `${e.kind}:${e.key}`;
    if (used.has(id)) return;
    used.add(id);
    out.push(e);
  };

  add(top('org'));
  add(top('country'));
  add(top('role') ?? top('function') ?? top('sector'));
  if (remoteCount > 0 && out.length < 4) {
    add({
      kind: 'work',
      key: 'Remote',
      label: WORK_STYLE_REMOTE_LABEL,
      count: remoteCount,
    });
  }
  for (const kind of ['contract', 'hub', 'sector', 'function', 'role', 'org', 'country'] as SuggestKind[]) {
    if (out.length >= 4) break;
    add(top(kind));
  }
  return out.slice(0, 4);
}

/** `@` kind chooser (partial `@or` → org; `@con` → contract). */
export function matchingAtKinds(rawKind: string): AtKind[] {
  const n = rawKind.trim().toLowerCase();
  if (!n) return [...AT_KINDS];
  return AT_KINDS.filter((k) => k.startsWith(n));
}

export function tokenFromEntry(entry: CatalogEntry): ComposerToken | null {
  if (entry.kind === 'title') return null;
  if (entry.kind === 'work') {
    return { kind: 'work', key: 'Remote', label: entry.label };
  }
  return { kind: entry.kind, key: entry.key, label: entry.label };
}

/** Add or refresh a token (dedupe by kind+key; move to end). */
export function addToken(tokens: ComposerToken[], next: ComposerToken): ComposerToken[] {
  return [...tokens.filter((t) => !(t.kind === next.kind && t.key === next.key)), next];
}

export function removeToken(tokens: ComposerToken[], kind: ComposerTokenKind, key: string): ComposerToken[] {
  return tokens.filter((t) => !(t.kind === kind && t.key === key));
}

function matchesOne(job: ComposerJob, token: ComposerToken): boolean {
  if (token.kind === 'org') return job.org === token.key;
  if (token.kind === 'country') return job.iso === token.key;
  if (token.kind === 'sector') return (job.facts?.sectors ?? []).includes(token.key);
  if (token.kind === 'role') return (job.facts?.roles ?? []).includes(token.key);
  if (token.kind === 'function') return (job.facts?.functions ?? []).includes(token.key);
  if (token.kind === 'hub') return hubMembership(job).includes(token.key);
  if (token.kind === 'state') return false; // state chips not in @ picker yet
  if (token.kind === 'contract') return job.facts?.contract === token.key;
  if (token.kind === 'work') return isRemoteModality(job);
  return true;
}

/** AND across kinds; OR within the same kind. */
export function jobMatchesTokens(job: ComposerJob, tokens: ComposerToken[]): boolean {
  if (tokens.length === 0) return true;
  const byKind = new Map<ComposerTokenKind, ComposerToken[]>();
  for (const t of tokens) {
    const list = byKind.get(t.kind) ?? [];
    list.push(t);
    byKind.set(t.kind, list);
  }
  for (const list of byKind.values()) {
    if (!list.some((t) => matchesOne(job, t))) return false;
  }
  return true;
}

export function pickAction(entry: CatalogEntry): ComposerPick {
  const token = tokenFromEntry(entry);
  if (token) return { action: 'token', token };
  return { action: 'query', text: entry.label };
}

/** Keep LandingKind helper available for path tests. */
export { isLandingKind };
