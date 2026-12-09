import { emptyDraft, insertMention, insertPlainText, setTailText } from '../site/composerDraft';
import { commitPromotedSnapshot, promoteCommitSnapshot } from '../site/composerPromote';

describe('composerPromote', () => {
  it('strips connectors and keeps wash with country mention', () => {
    let d = emptyDraft();
    d = setTailText(d, 'wash at ');
    d = insertMention(d, { kind: 'country', key: 'GB', label: 'United Kingdom' });
    const snap = commitPromotedSnapshot(d);
    expect(snap.text).toBe('wash');
    expect(snap.mentions.map((m) => `${m.kind}:${m.key}`)).toEqual(['country:GB']);
  });

  it('promotes UK / Britain / united kingdom aliases', () => {
    expect(promoteCommitSnapshot({ text: 'uk', mentions: [] }).mentions[0]?.key).toBe('GB');
    expect(promoteCommitSnapshot({ text: 'britain', mentions: [] }).mentions[0]?.key).toBe('GB');
    expect(promoteCommitSnapshot({ text: 'united kingdom', mentions: [] }).mentions[0]?.key).toBe('GB');
    expect(promoteCommitSnapshot({ text: 'uk', mentions: [] }).text).toBe('');
  });

  it('promotes usa to US', () => {
    const snap = promoteCommitSnapshot({ text: 'usa', mentions: [] });
    expect(snap.mentions[0]?.key).toBe('US');
    expect(snap.text).toBe('');
  });

  it('promotes jobs in Kenya', () => {
    const snap = promoteCommitSnapshot({ text: 'jobs in Kenya', mentions: [] });
    expect(snap.mentions.map((m) => `${m.kind}:${m.key}`)).toEqual(['country:KE']);
    expect(snap.text).toBe('');
  });

  it('never drops an existing @ mention', () => {
    let d = emptyDraft();
    d = insertMention(d, { kind: 'org', key: 'UNICEF', label: 'UNICEF' });
    d = insertPlainText(d, 'wash at');
    const snap = commitPromotedSnapshot(d);
    expect(snap.mentions.some((m) => m.kind === 'org' && m.key === 'UNICEF')).toBe(true);
  });

  it('promotes exact org label from catalogue', () => {
    const snap = promoteCommitSnapshot(
      { text: 'Nature Conservancy climate', mentions: [] },
      { orgs: [{ key: 'Nature Conservancy', label: 'Nature Conservancy' }] },
    );
    expect(snap.mentions.some((m) => m.kind === 'org' && m.key === 'Nature Conservancy')).toBe(true);
    expect(snap.text).toBe('climate');
  });

  it('keeps social work (work is not always a stop)', () => {
    const snap = promoteCommitSnapshot({ text: 'social work', mentions: [] });
    expect(snap.text).toBe('social work');
  });
});
