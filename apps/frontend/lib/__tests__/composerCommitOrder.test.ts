import {
  commitSnapshot,
  draftAfterCommit,
  draftFromSnapshot,
  emptyDraft,
  insertMention,
  isDirty,
  plainText,
  setTailText,
} from '../site/composerDraft';
import { commitPromotedSnapshot } from '../site/composerPromote';

const NG = { kind: 'country' as const, key: 'NG', label: 'Nigeria' };
const UNICEF = { kind: 'org' as const, key: 'UNICEF', label: 'UNICEF' };

/** What the composer does on Enter: promote, then rebuild the draft to show. */
function commit(draft: ReturnType<typeof emptyDraft>) {
  const snap = commitPromotedSnapshot(draft);
  return { snap, shown: draftAfterCommit(draft, snap) };
}

describe('draftAfterCommit keeps the order the visitor typed', () => {
  it('free text, then an @pick: the text stays first (the reported bug)', () => {
    let d = setTailText(emptyDraft(), 'monitoring officer @');
    d = insertMention(d, NG);
    expect(plainText(d)).toBe('monitoring officer @Nigeria ');

    const { snap, shown } = commit(d);
    expect(plainText(shown).trim()).toBe('monitoring officer @Nigeria');
    expect(shown.segments.map((s) => s.type)).toEqual(['text', 'mention']);
    // The old behaviour, for contrast: the mention was moved to the front.
    expect(draftFromSnapshot(snap).segments.map((s) => s.type)).toEqual(['mention']);
    expect(draftFromSnapshot(snap).tailText).toBe('monitoring officer');
  });

  it('an @pick, then free text: the mention stays first', () => {
    let d = insertMention(setTailText(emptyDraft(), '@'), NG);
    d = setTailText(d, ' programme manager');
    const { shown } = commit(d);
    expect(plainText(shown).trim()).toBe('@Nigeria programme manager');
  });

  it('text, mention, text, mention: every run keeps its place', () => {
    let d = insertMention(setTailText(emptyDraft(), 'wash @'), NG);
    d = setTailText(d, ' advisor @');
    d = insertMention(d, UNICEF);
    const { shown } = commit(d);
    expect(plainText(shown).replace(/\s+/g, ' ').trim()).toBe('wash @Nigeria advisor @UNICEF');
  });

  it('still drops stop-words, in place', () => {
    let d = insertMention(setTailText(emptyDraft(), 'jobs in health @'), UNICEF);
    const { snap, shown } = commit(d);
    expect(snap.text).toBe('health');
    expect(plainText(shown).trim()).toBe('health @UNICEF');
  });

  it('a country typed as plain text becomes a mention after the typed items', () => {
    const d = setTailText(emptyDraft(), 'officer Kenya');
    const { snap, shown } = commit(d);
    expect(snap.mentions.map((m) => m.key)).toEqual(['KE']);
    expect(plainText(shown).trim()).toBe('officer @Kenya');
  });

  it('plain text with no mentions is unchanged', () => {
    const { shown } = commit(setTailText(emptyDraft(), 'monitoring officer'));
    expect(shown.segments).toEqual([]);
    expect(shown.tailText).toBe('monitoring officer');
  });

  it('only a mention: no stray text', () => {
    const d = insertMention(setTailText(emptyDraft(), '@'), NG);
    const { shown } = commit(d);
    expect(shown.segments.map((s) => s.type)).toEqual(['mention']);
    expect(shown.tailText.trim()).toBe('');
  });

  it('the same mention picked twice shows once', () => {
    let d = insertMention(setTailText(emptyDraft(), 'a @'), NG);
    d = insertMention(setTailText(d, ' b @'), NG);
    const { shown } = commit(d);
    expect(shown.segments.filter((s) => s.type === 'mention')).toHaveLength(1);
  });

  it('is not dirty right after commit, and never ends a segments list with text', () => {
    for (const build of [
      () => insertMention(setTailText(emptyDraft(), 'monitoring officer @'), NG),
      () => setTailText(insertMention(setTailText(emptyDraft(), '@'), NG), ' programme manager'),
      () => setTailText(emptyDraft(), 'officer Kenya'),
    ]) {
      const d = build();
      const { snap, shown } = commit(d);
      expect(isDirty(shown, snap)).toBe(false);
      expect(commitSnapshot(shown)).toEqual({
        text: snap.text,
        mentions: snap.mentions.map((m) => expect.objectContaining({ kind: m.kind, key: m.key })),
      });
      const last = shown.segments[shown.segments.length - 1];
      expect(last === undefined || last.type === 'mention').toBe(true);
    }
  });

  it('committing the shown draft again changes nothing (stable)', () => {
    let d = insertMention(setTailText(emptyDraft(), 'monitoring officer @'), NG);
    const once = commit(d);
    const twice = commit(once.shown);
    expect(plainText(twice.shown)).toBe(plainText(once.shown));
    expect(twice.snap.text).toBe(once.snap.text);
  });

  it('falls back to the old layout if the snapshot is not made of the draft words', () => {
    const d = setTailText(emptyDraft(), 'alpha beta');
    const shown = draftAfterCommit(d, { text: 'gamma', mentions: [] });
    expect(shown).toEqual(draftFromSnapshot({ text: 'gamma', mentions: [] }));
  });
});
