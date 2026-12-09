/**
 * Commit-time promotion: strip connectors/stops; promote country names/aliases to mentions.
 * Mentions already in the draft are never removed.
 */

import { countryName, isoFromName, nameKey } from './countries';
import {
  commitSnapshot,
  newMentionId,
  type CommitSnapshot,
  type ComposerDraft,
  type DraftMention,
} from './composerDraft';
import type { ComposerTokenKind } from './composerSuggest';

/** Whole-word stop / connector tokens dropped from free text on commit. */
export const COMMIT_STOP = new Set([
  'a',
  'an',
  'and',
  'as',
  'at',
  'based',
  'for',
  'from',
  'in',
  'job',
  'jobs',
  'of',
  'on',
  'or',
  'role',
  'roles',
  'the',
  'to',
  'with',
  'within',
  // "work" alone is often a connector ("work in Kenya"); keep if other meaning needed via @Remote
  'work',
]);

export type PromoteCatalogue = {
  /** Exact org labels/keys (case-sensitive key preferred; label match via nameKey). */
  orgs?: Array<{ key: string; label: string }>;
};

function kindKey(m: Pick<DraftMention, 'kind' | 'key'>): string {
  return `${m.kind}:${m.key}`;
}

function addMention(
  mentions: DraftMention[],
  kind: ComposerTokenKind,
  key: string,
  label: string,
): DraftMention[] {
  if (mentions.some((m) => m.kind === kind && m.key === key)) return mentions;
  return [...mentions, { id: newMentionId(), kind, key, label }];
}

/**
 * Longest-first phrase scan: replace country aliases/names in free text with mentions.
 * Returns remaining text tokens (whitespace-joined later) and updated mentions.
 */
function promoteCountriesFromText(
  text: string,
  mentions: DraftMention[],
): { rest: string; mentions: DraftMention[] } {
  const lower = text.replace(/\s+/g, ' ').trim();
  if (!lower) return { rest: '', mentions };

  // Build candidate phrases from aliases + common multi-word names present as substrings.
  // Walk tokens; try multi-word windows longest first (max 6 words).
  const tokens = lower.split(' ').filter(Boolean);
  const used = new Array(tokens.length).fill(false);
  let nextMentions = mentions;

  for (let win = Math.min(6, tokens.length); win >= 1; win--) {
    for (let i = 0; i + win <= tokens.length; i++) {
      if (used.slice(i, i + win).some(Boolean)) continue;
      const phrase = tokens.slice(i, i + win).join(' ');
      // Skip pure stop words as country (e.g. "in")
      if (win === 1 && COMMIT_STOP.has(phrase.toLowerCase())) continue;
      const iso = isoFromName(phrase);
      if (!iso) continue;
      const label = countryName(iso) || phrase;
      nextMentions = addMention(nextMentions, 'country', iso, label);
      for (let j = i; j < i + win; j++) used[j] = true;
    }
  }

  const restTokens = tokens.filter((_, i) => !used[i]);
  return { rest: restTokens.join(' '), mentions: nextMentions };
}

function promoteOrgsFromText(
  text: string,
  mentions: DraftMention[],
  catalogue?: PromoteCatalogue,
): { rest: string; mentions: DraftMention[] } {
  const orgs = catalogue?.orgs;
  if (!orgs?.length || !text.trim()) return { rest: text, mentions };

  // Longest label first
  const ranked = [...orgs].sort((a, b) => b.label.length - a.label.length);
  let rest = ` ${text.replace(/\s+/g, ' ').trim()} `;
  let next = mentions;
  for (const org of ranked) {
    const label = org.label.trim();
    if (label.length < 3) continue;
    const re = new RegExp(`(^|\\s)${label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?=\\s|$)`, 'i');
    if (!re.test(rest)) continue;
    rest = rest.replace(re, ' ');
    next = addMention(next, 'org', org.key, org.label);
  }
  return { rest: rest.replace(/\s+/g, ' ').trim(), mentions: next };
}

function stripStopTokens(text: string): string {
  return text
    .split(/\s+/)
    .filter((t) => t && !COMMIT_STOP.has(t.toLowerCase()))
    .join(' ')
    .trim();
}

/**
 * Clean a commit snapshot: promote countries (and optional orgs), strip stops/connectors.
 */
export function promoteCommitSnapshot(
  snap: CommitSnapshot,
  catalogue?: PromoteCatalogue,
): CommitSnapshot {
  let mentions = [...snap.mentions];
  let text = (snap.text || '').replace(/\s+/g, ' ').trim();

  const orgStep = promoteOrgsFromText(text, mentions, catalogue);
  text = orgStep.rest;
  mentions = orgStep.mentions;

  const countryStep = promoteCountriesFromText(text, mentions);
  text = countryStep.rest;
  mentions = countryStep.mentions;

  text = stripStopTokens(text);

  return { text, mentions };
}

/** Commit from draft with promotion applied. */
export function commitPromotedSnapshot(
  draft: ComposerDraft,
  catalogue?: PromoteCatalogue,
): CommitSnapshot {
  return promoteCommitSnapshot(commitSnapshot(draft), catalogue);
}

/** Re-promote a stored Recent search snapshot (best-effort cleanup of leftovers). */
export function promoteStoredSearch(
  text: string,
  mentions: Array<{ kind: string; key: string; label: string }>,
): CommitSnapshot {
  const snap: CommitSnapshot = {
    text,
    mentions: mentions.map((m, i) => ({
      id: `promo-${i}`,
      kind: m.kind as ComposerTokenKind,
      key: m.key,
      label: m.label,
    })),
  };
  return promoteCommitSnapshot(snap);
}

/** Exported for tests — nameKey re-export not required. */
export { nameKey };
