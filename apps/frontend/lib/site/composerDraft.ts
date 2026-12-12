/**
 * UX-32 composer — pure draft model (no React/DOM).
 * Completed segments live in `segments` (text runs between mentions, then mention atoms);
 * active typing always lives in `tailText`. Segments never end with a text segment.
 */

import { WORK_STYLE_REMOTE_LABEL } from './jobs';
import { parseAtQuery, type ComposerTokenKind } from './composerSuggest';

export type DraftMention = {
  id: string;
  kind: ComposerTokenKind;
  key: string;
  label: string;
};

export type DraftSegment =
  | { type: 'text'; text: string }
  | { type: 'mention'; mention: DraftMention };

/** Completed parts only; `tailText` is the active typing run. */
export type ComposerDraft = {
  segments: DraftSegment[];
  tailText: string;
};

export type CommitSnapshot = {
  /** Whitespace-normalized free text for `matchesText` (mention labels excluded). */
  text: string;
  /** Deduped by kind+key; document order preserved. */
  mentions: DraftMention[];
};

export type DemoStep =
  | { kind: 'text'; text: string }
  | { kind: 'mention'; mention: { kind: ComposerTokenKind; key: string; label: string } };

/** Locked ghost-demo scripts (composer-cursor-model-plan §3.2). */
export const DEMO_SCRIPTS: DemoStep[][] = [
  [
    { kind: 'text', text: 'MEAL Officer ' },
    { kind: 'mention', mention: { kind: 'country', key: 'US', label: 'United States' } },
    { kind: 'mention', mention: { kind: 'org', key: 'Church World Service', label: 'Church World Service' } },
  ],
  [
    { kind: 'mention', mention: { kind: 'org', key: 'Plan International', label: 'Plan International' } },
    { kind: 'text', text: 'Programme Manager ' },
    { kind: 'mention', mention: { kind: 'country', key: 'NG', label: 'Nigeria' } },
  ],
  [
    { kind: 'mention', mention: { kind: 'country', key: 'ET', label: 'Ethiopia' } },
    { kind: 'mention', mention: { kind: 'work', key: 'Remote', label: WORK_STYLE_REMOTE_LABEL } },
    { kind: 'text', text: 'Education in Emergencies Officer ' },
    { kind: 'mention', mention: { kind: 'org', key: "SOS Children's Villages", label: "SOS Children's Villages" } },
  ],
  [
    { kind: 'mention', mention: { kind: 'work', key: 'Remote', label: WORK_STYLE_REMOTE_LABEL } },
    { kind: 'text', text: 'WASH Coordinator ' },
    { kind: 'mention', mention: { kind: 'org', key: 'WaterAid', label: 'WaterAid' } },
    { kind: 'mention', mention: { kind: 'country', key: 'GB', label: 'United Kingdom' } },
  ],
  [
    { kind: 'text', text: 'Climate & Resilience Specialist ' },
    { kind: 'mention', mention: { kind: 'org', key: 'Nature Conservancy', label: 'Nature Conservancy' } },
    { kind: 'mention', mention: { kind: 'country', key: 'BR', label: 'Brazil' } },
  ],
];

let mentionIdCounter = 0;

export function newMentionId(): string {
  mentionIdCounter += 1;
  return `m${mentionIdCounter}`;
}

export function emptyDraft(): ComposerDraft {
  return { segments: [], tailText: '' };
}

export type MentionInput = {
  id?: string;
  kind: ComposerTokenKind;
  key: string;
  label: string;
};

function normalizeMatchText(raw: string): string {
  return raw.replace(/\s+/g, ' ').trim();
}

function kindKey(m: Pick<DraftMention, 'kind' | 'key'>): string {
  return `${m.kind}:${m.key}`;
}

function stripKindKey(segments: DraftSegment[], kind: ComposerTokenKind, key: string): DraftSegment[] {
  return segments.filter(
    (s) => s.type !== 'mention' || !(s.mention.kind === kind && s.mention.key === key),
  );
}

function textPartsFromSegments(segments: DraftSegment[]): string {
  let out = '';
  for (const seg of segments) {
    if (seg.type === 'text') out += seg.text;
  }
  return out;
}

export function insertMention(draft: ComposerDraft, mention: MentionInput): ComposerDraft {
  const at = parseAtQuery(draft.tailText);
  const flushedText = at ? at.before : draft.tailText;
  const id = mention.id ?? newMentionId();
  const atom: DraftMention = { id, kind: mention.kind, key: mention.key, label: mention.label };

  let segments = stripKindKey(draft.segments, mention.kind, mention.key);
  if (flushedText) {
    segments = [...segments, { type: 'text', text: flushedText }];
  }
  segments = [...segments, { type: 'mention', mention: atom }];

  // Trailing space so typing continues like normal text after an @pick.
  return { segments, tailText: ' ' };
}

export function insertPlainText(draft: ComposerDraft, text: string): ComposerDraft {
  if (!text) return draft;
  return { ...draft, tailText: draft.tailText + text };
}

export function setTailText(draft: ComposerDraft, text: string): ComposerDraft {
  return { ...draft, tailText: text };
}

/**
 * Keep the invariant: segments never end with a text run — active typing lives in `tailText`.
 * After mention removal, leftover flushed text must return to the editable tail (not a dead span).
 */
function foldTrailingText(segments: DraftSegment[], tailText: string): ComposerDraft {
  if (segments.length === 0) return { segments, tailText };
  const last = segments[segments.length - 1];
  if (last.type !== 'text') return { segments, tailText };
  return {
    segments: segments.slice(0, -1),
    tailText: last.text + tailText,
  };
}

export function backspace(draft: ComposerDraft): ComposerDraft {
  if (draft.tailText.length > 0) {
    // After an @pick we leave a trailing space; one Backspace should remove the mention, not nibble the space.
    const last = draft.segments[draft.segments.length - 1];
    if (/^\s+$/.test(draft.tailText) && last?.type === 'mention') {
      return foldTrailingText(draft.segments.slice(0, -1), '');
    }
    return { ...draft, tailText: draft.tailText.slice(0, -1) };
  }
  if (draft.segments.length === 0) return draft;

  const segments = [...draft.segments];
  const last = segments.pop();
  if (!last) return draft;

  if (last.type === 'mention') {
    return foldTrailingText(segments, '');
  }

  // Text segment with empty tail: delete one char and keep the rest editable in tailText.
  return { segments, tailText: last.text.slice(0, -1) };
}

export function removeMention(draft: ComposerDraft, id: string): ComposerDraft {
  const segments = draft.segments.filter((s) => s.type !== 'mention' || s.mention.id !== id);
  const last = segments[segments.length - 1];
  // Drop the synthetic post-mention space when folding flushed text back into the editable tail.
  const tail =
    last?.type === 'text' && /^\s+$/.test(draft.tailText) ? '' : draft.tailText;
  return foldTrailingText(segments, tail);
}

export function activeAtQuery(draft: ComposerDraft) {
  return parseAtQuery(draft.tailText);
}

/** Human-readable serialisation (`@Label` for mention atoms). */
export function plainText(draft: ComposerDraft): string {
  let out = '';
  for (const seg of draft.segments) {
    if (seg.type === 'text') out += seg.text;
    else out += `@${seg.mention.label}`;
  }
  out += draft.tailText;
  return out;
}

/** Free text only — for committed `matchesText`. */
export function textForMatches(draft: ComposerDraft): string {
  return textPartsFromSegments(draft.segments) + draft.tailText;
}

export function mentionsOf(draft: ComposerDraft): DraftMention[] {
  const out: DraftMention[] = [];
  for (const seg of draft.segments) {
    if (seg.type === 'mention') out.push(seg.mention);
  }
  return out;
}

function dedupeMentionsPreservingOrder(mentions: DraftMention[]): DraftMention[] {
  const seen = new Set<string>();
  const out: DraftMention[] = [];
  for (const m of mentions) {
    const k = kindKey(m);
    if (seen.has(k)) continue;
    seen.add(k);
    out.push(m);
  }
  return out;
}

export function commitSnapshot(draft: ComposerDraft): CommitSnapshot {
  return {
    text: normalizeMatchText(textForMatches(draft)),
    mentions: dedupeMentionsPreservingOrder(mentionsOf(draft)),
  };
}

function snapshotsEqual(a: CommitSnapshot, b: CommitSnapshot): boolean {
  if (a.text !== b.text) return false;
  if (a.mentions.length !== b.mentions.length) return false;
  for (let i = 0; i < a.mentions.length; i++) {
    const x = a.mentions[i];
    const y = b.mentions[i];
    if (x.kind !== y.kind || x.key !== y.key) return false;
  }
  return true;
}

export function isDirty(draft: ComposerDraft, committed: CommitSnapshot | null): boolean {
  const snap = commitSnapshot(draft);
  if (!committed) {
    return snap.text !== '' || snap.mentions.length > 0;
  }
  return !snapshotsEqual(snap, committed);
}

/**
 * The draft to show after Enter: the same order the visitor typed, cleaned to match `snap`.
 *
 * `snap` is the commit result after promotion (stop-words dropped, country/org names turned into
 * mentions). Mentions the visitor picked stay where they are; each text run keeps only the words
 * `snap` kept; a mention promoted from plain text is appended at the end. Unlike
 * `draftFromSnapshot` (mentions first, then one text run), `free text @Nigeria` stays that way.
 * If `snap.text` is not made of the draft's own words in order, falls back to `draftFromSnapshot`.
 */
export function draftAfterCommit(draft: ComposerDraft, snap: CommitSnapshot): ComposerDraft {
  type Item =
    | { type: 'text'; words: string[]; leading: string }
    | { type: 'mention'; mention: DraftMention };
  const snapWords = snap.text.split(/\s+/).filter(Boolean);
  let next = 0;
  const seen = new Set<string>();
  const items: Item[] = [];

  const sources: DraftSegment[] = [...draft.segments, { type: 'text', text: draft.tailText }];
  for (const seg of sources) {
    if (seg.type === 'mention') {
      const k = kindKey(seg.mention);
      if (seen.has(k)) continue;
      seen.add(k);
      items.push({ type: 'mention', mention: seg.mention });
      continue;
    }
    const words: string[] = [];
    for (const w of seg.text.split(/\s+/).filter(Boolean)) {
      if (next < snapWords.length && w === snapWords[next]) {
        words.push(w);
        next += 1;
      }
    }
    // Text typed after a mention starts with the space left behind the pick; keep it.
    items.push({ type: 'text', words, leading: /^\s/.test(seg.text) ? ' ' : '' });
  }
  if (next !== snapWords.length) return draftFromSnapshot(snap);

  // Mentions promoted from the text come after everything the visitor typed.
  for (const m of snap.mentions) {
    const k = kindKey(m);
    if (seen.has(k)) continue;
    seen.add(k);
    items.push({ type: 'mention', mention: { ...m, id: m.id || newMentionId() } });
  }

  const segments: DraftSegment[] = [];
  let tailText = '';
  // The last thing shown: a text run there is the editable tail, never a flushed segment.
  let last = -1;
  items.forEach((item, i) => {
    if (item.type === 'mention' || item.words.length > 0) last = i;
  });
  items.forEach((item, i) => {
    if (item.type === 'mention') {
      segments.push({ type: 'mention', mention: item.mention });
      return;
    }
    if (item.words.length === 0) return;
    const text = item.leading + item.words.join(' ');
    if (i === last) tailText = text;
    // A run followed by something keeps a trailing space so the words never run together.
    else segments.push({ type: 'text', text: `${text} ` });
  });
  return { segments, tailText };
}

export function draftFromSnapshot(snap: CommitSnapshot): ComposerDraft {
  const segments: DraftSegment[] = snap.mentions.map((m) => ({
    type: 'mention',
    mention: { ...m, id: newMentionId() },
  }));
  return { segments, tailText: snap.text };
}