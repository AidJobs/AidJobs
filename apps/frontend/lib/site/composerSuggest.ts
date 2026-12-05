/**
 * UX-32 composer: pure suggestion helpers (no LLM).
 * Catalogues come from open jobs already on the page; empty counts never surface.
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
import { WORK_STYLE_REMOTE_LABEL } from './jobs';

export type ComposerJob = {
  id: string;
  title: string;
  org: string;
  iso: string | null;
  org_type?: string | null;
  facts?: {
    sectors?: string[];
    functions?: string[];
    roles?: string[];
    sector_primary?: Array<{ browse?: string | null }>;
  } | null;
};

export type SuggestKind = LandingKind | 'title' | 'work';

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
  /** Set when `@org` / `@country` / … is complete. */
  kind: LandingKind | null;
  /** Partial kind text after `@` when incomplete (e.g. `or` for `@or`). */
  rawKind: string;
  /** Type-to-filter text after a complete kind. */
  filter: string;
  /** Query with the trailing `@…` token removed. */
  before: string;
};

export type ComposerPick =
  | { action: 'filter'; facet: 'org' | 'country' | 'sector'; key: string }
  | { action: 'work' }
  | { action: 'navigate'; href: string }
  | { action: 'query'; text: string };

const GROUP_ORDER: Array<{ id: SuggestKind; title: string }> = [
  { id: 'country', title: 'Countries' },
  { id: 'org', title: 'Organisations' },
  { id: 'role', title: 'Roles' },
  { id: 'function', title: 'Functions' },
  { id: 'sector', title: 'Sectors' },
  { id: 'hub', title: 'Hubs' },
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
  if (ot === 'ngo' || ot === 'ingo' || ot === 'foundation' || NONPROFIT_RE.test(org)) add('nonprofit');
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

/** Build catalogue entries with counts > 0 only. */
export function buildCatalog(jobs: ComposerJob[]): CatalogEntry[] {
  const orgs = new Map<string, { label: string; count: number }>();
  const countries = new Map<string, { label: string; count: number }>();
  const sectors = new Map<string, { label: string; count: number }>();
  const functions = new Map<string, { label: string; count: number }>();
  const roles = new Map<string, { label: string; count: number }>();
  const hubs = new Map<string, { label: string; count: number }>();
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
  // Bare `@` at the end (optionally after whitespace).
  const bare = query.match(/(^|[\s])@$/);
  if (bare && bare.index !== undefined) {
    const lead = bare[1] ?? '';
    return { kind: null, rawKind: '', filter: '', before: query.slice(0, bare.index + lead.length) };
  }
  // `@kind` or `@kind filter` — kind letters required (so "email @ mid" stays free text).
  const m = query.match(/(^|[\s])@([a-z]+)(?:\s+([\s\S]*))?$/i);
  if (!m || m.index === undefined) return null;
  const lead = m[1] ?? '';
  const rawKind = (m[2] ?? '').toLowerCase();
  const filter = (m[3] ?? '').trim();
  const before = query.slice(0, m.index + lead.length);
  if (isLandingKind(rawKind)) {
    return { kind: rawKind, rawKind, filter, before };
  }
  return { kind: null, rawKind, filter: '', before };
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
  for (const kind of ['hub', 'sector', 'function', 'role', 'org', 'country'] as SuggestKind[]) {
    if (out.length >= 4) break;
    add(top(kind));
  }
  return out.slice(0, 4);
}

/** Landing kinds for the `@` kind chooser (partial `@or` → org). */
export function matchingAtKinds(rawKind: string): LandingKind[] {
  const n = rawKind.trim().toLowerCase();
  const kinds: LandingKind[] = ['org', 'country', 'role', 'hub', 'sector', 'function'];
  if (!n) return kinds;
  return kinds.filter((k) => k.startsWith(n));
}

export function pickAction(entry: CatalogEntry): ComposerPick {
  if (entry.kind === 'work') return { action: 'work' };
  if (entry.kind === 'title') return { action: 'query', text: entry.label };
  if (entry.kind === 'org' || entry.kind === 'country' || entry.kind === 'sector') {
    return { action: 'filter', facet: entry.kind, key: entry.key };
  }
  if (entry.href) return { action: 'navigate', href: entry.href };
  return { action: 'query', text: entry.label };
}
