import { WORK_STYLE_REMOTE_LABEL } from '../site/jobs';
import {
  activeAtQuery,
  backspace,
  commitSnapshot,
  DEMO_SCRIPTS,
  draftFromSnapshot,
  emptyDraft,
  insertMention,
  insertPlainText,
  isDirty,
  mentionsOf,
  plainText,
  removeMention,
  setTailText,
  textForMatches,
} from '../site/composerDraft';

describe('emptyDraft', () => {
  it('starts with no segments and empty tail', () => {
    const d = emptyDraft();
    expect(d.segments).toEqual([]);
    expect(d.tailText).toBe('');
    expect(commitSnapshot(d)).toEqual({ text: '', mentions: [] });
    expect(isDirty(d, null)).toBe(false);
  });
});

describe('setTailText and insertPlainText', () => {
  it('replaces the active typing run', () => {
    let d = emptyDraft();
    d = setTailText(d, 'hello');
    expect(d.tailText).toBe('hello');
    expect(textForMatches(d)).toBe('hello');
  });

  it('appends plain text when used as a low-level helper', () => {
    let d = setTailText(emptyDraft(), 'MEAL ');
    d = insertPlainText(d, 'Officer');
    expect(d.tailText).toBe('MEAL Officer');
    expect(plainText(d)).toBe('MEAL Officer');
  });

  it('free-text mention pick clears the typed needle before inserting', () => {
    // Composer applyEntry passes empty tail outside @ mode so Enter does not AND leftover text.
    let d = setTailText(emptyDraft(), 'unicef');
    d = insertMention({ ...d, tailText: '' }, { kind: 'org', key: 'UNICEF', label: 'UNICEF' });
    expect(d.tailText).toBe(' ');
    expect(mentionsOf(d)).toEqual([
      expect.objectContaining({ kind: 'org', key: 'UNICEF', label: 'UNICEF' }),
    ]);
    expect(textForMatches(d).trim()).toBe('');
  });

  it('title-word pick replaces the tail needle via setTailText', () => {
    let d = setTailText(emptyDraft(), 'offic');
    d = setTailText(d, 'Officer ');
    expect(d.tailText).toBe('Officer ');
    expect(plainText(d)).toBe('Officer ');
  });
});

describe('insertMention', () => {
  it('strips trailing @org query and flushes text before the @', () => {
    let d = setTailText(emptyDraft(), 'find roles @org unicef');
    d = insertMention(d, { kind: 'org', key: 'UNICEF', label: 'UNICEF' });
    expect(d.tailText).toBe(' ');
    expect(d.segments).toEqual([
      { type: 'text', text: 'find roles ' },
      { type: 'mention', mention: expect.objectContaining({ kind: 'org', key: 'UNICEF', label: 'UNICEF' }) },
    ]);
    expect(plainText(d)).toBe('find roles @UNICEF ');
    expect(textForMatches(d).trimEnd()).toBe('find roles');
  });

  it('allows two mentions without commit; list-unchanged semantics use empty commit baseline', () => {
    let d = setTailText(emptyDraft(), 'MEAL Officer ');
    d = insertMention(d, { kind: 'country', key: 'US', label: 'United States' });
    d = insertPlainText(d, '@org Church');
    d = insertMention(d, { kind: 'org', key: 'Church World Service', label: 'Church World Service' });
    expect(mentionsOf(d)).toHaveLength(2);
    expect(isDirty(d, null)).toBe(true);
    expect(commitSnapshot(emptyDraft())).toEqual({ text: '', mentions: [] });
    expect(isDirty(d, commitSnapshot(emptyDraft()))).toBe(true);
  });

  it('dedupes kind+key by removing the older mention segment', () => {
    const firstId = 'keep-me';
    let d = emptyDraft();
    d = insertMention(d, { id: firstId, kind: 'country', key: 'US', label: 'United States' });
    d = insertPlainText(d, 'more ');
    d = insertMention(d, { kind: 'country', key: 'US', label: 'United States' });
    const mentions = mentionsOf(d);
    expect(mentions).toHaveLength(1);
    expect(mentions[0].id).not.toBe(firstId);
    expect(plainText(d)).toContain('@United States');
  });
});

describe('backspace', () => {
  it('deletes characters from tail before touching mentions', () => {
    let d = setTailText(emptyDraft(), 'ab');
    d = backspace(d);
    expect(d.tailText).toBe('a');
    d = backspace(d);
    expect(d.tailText).toBe('');
  });

  it('removes the last mention atom in one Backspace after the trailing space', () => {
    let d = insertMention(emptyDraft(), { kind: 'org', key: 'Plan International', label: 'Plan International' });
    expect(d.tailText).toBe(' ');
    const id = mentionsOf(d)[0].id;
    d = backspace(d);
    expect(mentionsOf(d)).toHaveLength(0);
    expect(d.segments).toEqual([]);
    expect(d.tailText).toBe('');
    expect(id).toBeTruthy();
  });

  it('folds flushed text back into the editable tail when Backspace clears the mention', () => {
    // Regression: pick after typing left "wa" in a dead span; typing "h" looked like "wa h".
    let d = setTailText(emptyDraft(), 'wa');
    d = insertMention(d, { kind: 'country', key: 'CH', label: 'Switzerland' });
    expect(d.segments).toEqual([
      { type: 'text', text: 'wa' },
      { type: 'mention', mention: expect.objectContaining({ key: 'CH' }) },
    ]);
    expect(d.tailText).toBe(' ');
    d = backspace(d);
    expect(mentionsOf(d)).toHaveLength(0);
    expect(d.segments).toEqual([]);
    expect(d.tailText).toBe('wa');
    d = insertPlainText(d, 'h');
    expect(d.tailText).toBe('wah');
    expect(d.segments).toEqual([]);
    expect(plainText(d)).toBe('wah');
  });

  it('moves a trailing text segment into tailText when backspacing with an empty tail', () => {
    let d = emptyDraft();
    d = insertMention(d, { kind: 'org', key: 'A', label: 'A' });
    d = { segments: [...d.segments, { type: 'text' as const, text: 'xy' }], tailText: '' };
    d = backspace(d);
    expect(d.segments).toEqual([{ type: 'mention', mention: expect.objectContaining({ key: 'A' }) }]);
    expect(d.tailText).toBe('x');
  });
});

describe('removeMention', () => {
  it('drops a mention by id without affecting tail', () => {
    let d = setTailText(emptyDraft(), 'tail ');
    d = insertMention(d, { kind: 'country', key: 'NG', label: 'Nigeria' });
    d = insertMention(d, { kind: 'org', key: 'O1', label: 'One' });
    const dropId = mentionsOf(d)[0].id;
    d = removeMention(d, dropId);
    expect(mentionsOf(d)).toHaveLength(1);
    expect(mentionsOf(d)[0]).toMatchObject({ kind: 'org', key: 'O1' });
    expect(d.tailText).toBe(' ');
    expect(textForMatches(d)).toContain('tail ');
  });

  it('folds trailing text into the editable tail when the last mention is removed', () => {
    let d = setTailText(emptyDraft(), 'wash');
    d = insertMention(d, { kind: 'org', key: 'WaterAid', label: 'WaterAid' });
    const id = mentionsOf(d)[0].id;
    d = removeMention(d, id);
    expect(d.segments).toEqual([]);
    expect(d.tailText).toBe('wash');
  });
});

describe('activeAtQuery', () => {
  it('only inspects tailText', () => {
    let d = insertMention(setTailText(emptyDraft(), 'x '), {
      kind: 'country',
      key: 'ET',
      label: 'Ethiopia',
    });
    d = setTailText(d, '@country eth');
    expect(activeAtQuery(d)).toEqual({
      kind: 'country',
      rawKind: 'country',
      filter: 'eth',
      before: '',
    });
    expect(activeAtQuery(setTailText(d, 'no at here'))).toBeNull();
  });
});

describe('textForMatches and commitSnapshot', () => {
  it('excludes mention labels from match text', () => {
    let d = setTailText(emptyDraft(), 'WASH ');
    d = insertMention(d, { kind: 'org', key: 'WaterAid', label: 'WaterAid' });
    d = insertPlainText(d, 'Coordinator');
    expect(textForMatches(d).replace(/\s+/g, ' ').trim()).toBe('WASH Coordinator');
    expect(commitSnapshot(d)).toEqual({
      text: 'WASH Coordinator',
      mentions: [expect.objectContaining({ kind: 'org', key: 'WaterAid' })],
    });
  });

  it('normalizes whitespace in committed text', () => {
    const d = setTailText(emptyDraft(), '  climate   resilience  ');
    expect(commitSnapshot(d).text).toBe('climate resilience');
  });
});

describe('isDirty', () => {
  it('is false when draft matches committed snapshot', () => {
    let d = setTailText(emptyDraft(), 'Programme Manager ');
    d = insertMention(d, { kind: 'country', key: 'NG', label: 'Nigeria' });
    const committed = commitSnapshot(d);
    expect(isDirty(d, committed)).toBe(false);
  });

  it('is true after editing tail', () => {
    let d = setTailText(emptyDraft(), 'a');
    const committed = commitSnapshot(d);
    d = insertPlainText(d, 'b');
    expect(isDirty(d, committed)).toBe(true);
  });
});

describe('draftFromSnapshot', () => {
  it('restores mentions and tail text from a commit snapshot', () => {
    const snap = {
      text: 'Education lead',
      mentions: [{ id: 'x', kind: 'org' as const, key: 'WaterAid', label: 'WaterAid' }],
    };
    const d = draftFromSnapshot(snap);
    expect(d.tailText).toBe('Education lead');
    expect(mentionsOf(d)).toHaveLength(1);
    expect(commitSnapshot(d).text).toBe(snap.text);
    expect(commitSnapshot(d).mentions[0]).toMatchObject({ kind: 'org', key: 'WaterAid' });
  });
});

describe('DEMO_SCRIPTS', () => {
  it('locks exactly five ghost demo scripts', () => {
    expect(DEMO_SCRIPTS).toHaveLength(5);
  });

  it('script 3 matches location → remote → text → org', () => {
    const s = DEMO_SCRIPTS[2];
    expect(s[0]).toMatchObject({ kind: 'mention', mention: { kind: 'country', label: 'Ethiopia' } });
    expect(s[1]).toMatchObject({
      kind: 'mention',
      mention: { kind: 'work', key: 'Remote', label: WORK_STYLE_REMOTE_LABEL },
    });
    expect(s[2]).toMatchObject({ kind: 'text', text: 'Education in Emergencies Officer ' });
    expect(s[3]).toMatchObject({ kind: 'mention', mention: { label: "SOS Children's Villages" } });
  });

  it('can replay script 1 through draft helpers', () => {
    let d = emptyDraft();
    for (const step of DEMO_SCRIPTS[0]) {
      if (step.kind === 'text') d = insertPlainText(d, step.text);
      else d = insertMention(d, step.mention);
    }
    expect(plainText(d)).toBe('MEAL Officer @United States @Church World Service ');
    expect(textForMatches(d).trimEnd()).toBe('MEAL Officer');
    expect(mentionsOf(d)).toHaveLength(2);
  });
});