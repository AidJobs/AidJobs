/**
 * UX-32 PR 3 — device-local Recent (last 10). Same storage idea as Saved; no account.
 * Activity: landing open, job open (panel or leaf), committed composer search.
 */

import type { CommitSnapshot, DraftMention } from './composerDraft';
import type { LandingKind } from './landingPaths';

export const RECENT_KEY = 'aidjobs.recent';
export const RECENT_MAX = 10;

export const RECENT_EMPTY_COPY = 'Places and searches you open will show up here.';

export type RecentSearchMention = Pick<DraftMention, 'kind' | 'key' | 'label'>;

export type RecentLanding = {
  type: 'landing';
  kind: LandingKind;
  path: string;
  label: string;
  at: number;
};

export type RecentJob = {
  type: 'job';
  id: string;
  title: string;
  org: string;
  href: string;
  at: number;
};

export type RecentSearch = {
  type: 'search';
  text: string;
  mentions: RecentSearchMention[];
  at: number;
};

export type RecentItem = RecentLanding | RecentJob | RecentSearch;

export type RecentLandingInput = Omit<RecentLanding, 'at' | 'type'> & { at?: number };
export type RecentJobInput = Omit<RecentJob, 'at' | 'type'> & { at?: number };
export type RecentSearchInput = Omit<RecentSearch, 'at' | 'type'> & { at?: number };

function isLandingKind(value: unknown): value is LandingKind {
  return (
    value === 'org' ||
    value === 'country' ||
    value === 'hub' ||
    value === 'sector' ||
    value === 'function' ||
    value === 'role'
  );
}

function isSearchMention(value: unknown): value is RecentSearchMention {
  if (!value || typeof value !== 'object') return false;
  const m = value as Record<string, unknown>;
  return typeof m.kind === 'string' && typeof m.key === 'string' && typeof m.label === 'string';
}

export function parseRecent(raw: unknown): RecentItem[] {
  if (!Array.isArray(raw)) return [];
  const out: RecentItem[] = [];
  for (const row of raw) {
    if (!row || typeof row !== 'object') continue;
    const r = row as Record<string, unknown>;
    const at = typeof r.at === 'number' && Number.isFinite(r.at) ? r.at : 0;
    if (r.type === 'landing' && isLandingKind(r.kind) && typeof r.path === 'string' && typeof r.label === 'string') {
      out.push({ type: 'landing', kind: r.kind, path: r.path, label: r.label, at });
      continue;
    }
    if (
      r.type === 'job' &&
      typeof r.id === 'string' &&
      typeof r.title === 'string' &&
      typeof r.org === 'string' &&
      typeof r.href === 'string'
    ) {
      out.push({ type: 'job', id: r.id, title: r.title, org: r.org, href: r.href, at });
      continue;
    }
    if (r.type === 'search' && typeof r.text === 'string' && Array.isArray(r.mentions)) {
      const mentions = r.mentions.filter(isSearchMention);
      out.push({ type: 'search', text: r.text, mentions, at });
    }
  }
  return out;
}

export function readRecent(): RecentItem[] {
  if (typeof window === 'undefined') return [];
  try {
    const raw = localStorage.getItem(RECENT_KEY);
    if (!raw) return [];
    return parseRecent(JSON.parse(raw)).slice(0, RECENT_MAX);
  } catch {
    return [];
  }
}

export function writeRecent(items: RecentItem[]): void {
  if (typeof window === 'undefined') return;
  try {
    localStorage.setItem(RECENT_KEY, JSON.stringify(items.slice(0, RECENT_MAX)));
  } catch {
    /* storage unavailable */
  }
}

/** Stable identity for dedupe / bump-to-top (no timestamps, no result counts). */
export function recentIdentityKey(item: RecentItem): string {
  if (item.type === 'landing') return `landing:${item.path}`;
  if (item.type === 'job') return `job:${item.id}`;
  const mentionKeys = item.mentions.map((m) => `${m.kind}:${m.key}`).join(',');
  return `search:${item.text}|${mentionKeys}`;
}

export function pushRecent(list: RecentItem[], next: RecentItem): RecentItem[] {
  const key = recentIdentityKey(next);
  const rest = list.filter((item) => recentIdentityKey(item) !== key);
  return [next, ...rest].slice(0, RECENT_MAX);
}

/** Remove one Recent row by identity (does not clear the whole list). */
export function removeRecent(list: RecentItem[], target: RecentItem): RecentItem[] {
  const key = recentIdentityKey(target);
  return list.filter((item) => recentIdentityKey(item) !== key);
}

export function removeRecentItem(target: RecentItem): RecentItem[] {
  const next = removeRecent(readRecent(), target);
  writeRecent(next);
  return next;
}

export function isNonEmptyCommit(snap: CommitSnapshot): boolean {
  return snap.text.trim() !== '' || snap.mentions.length > 0;
}

export function recentFromCommit(snap: CommitSnapshot, at = Date.now()): RecentSearch | null {
  if (!isNonEmptyCommit(snap)) return null;
  return {
    type: 'search',
    text: snap.text,
    mentions: snap.mentions.map((m) => ({ kind: m.kind, key: m.key, label: m.label })),
    at,
  };
}

export function commitFromRecentSearch(item: RecentSearch): CommitSnapshot {
  return {
    text: item.text,
    mentions: item.mentions.map((m, i) => ({
      id: `recent-${i}`,
      kind: m.kind,
      key: m.key,
      label: m.label,
    })),
  };
}

export function recentSearchLabel(item: RecentSearch): string {
  const bits = [...item.mentions.map((m) => m.label), item.text.trim()].filter(Boolean);
  return bits.join(' · ') || 'Search';
}

export function recentRowLabel(item: RecentItem): string {
  if (item.type === 'landing') return item.label;
  if (item.type === 'job') return item.title;
  return recentSearchLabel(item);
}

export function recentRowHint(item: RecentItem): string {
  if (item.type === 'landing') {
    return item.kind === 'hub' ? 'Hub' : item.kind.charAt(0).toUpperCase() + item.kind.slice(1);
  }
  if (item.type === 'job') return item.org.replace(/\s+/g, ' ').trim() || 'Job';
  return 'Search';
}

/** True when this document load is a browser reload (skip re-recording). */
export function isDocumentReload(): boolean {
  if (typeof performance === 'undefined') return false;
  try {
    const entries = performance.getEntriesByType?.('navigation');
    const nav = entries?.[0] as PerformanceNavigationTiming | undefined;
    if (nav?.type === 'reload') return true;
  } catch {
    /* ignore */
  }
  return false;
}

export function recordRecentLanding(input: RecentLandingInput): RecentItem[] {
  const item: RecentLanding = {
    type: 'landing',
    kind: input.kind,
    path: input.path,
    label: input.label,
    at: input.at ?? Date.now(),
  };
  const next = pushRecent(readRecent(), item);
  writeRecent(next);
  return next;
}

export function recordRecentJob(input: RecentJobInput): RecentItem[] {
  const item: RecentJob = {
    type: 'job',
    id: input.id,
    title: input.title,
    org: input.org,
    href: input.href,
    at: input.at ?? Date.now(),
  };
  const next = pushRecent(readRecent(), item);
  writeRecent(next);
  return next;
}

export function recordRecentSearch(input: RecentSearchInput): RecentItem[] {
  const item: RecentSearch = {
    type: 'search',
    text: input.text,
    mentions: input.mentions,
    at: input.at ?? Date.now(),
  };
  const next = pushRecent(readRecent(), item);
  writeRecent(next);
  return next;
}
