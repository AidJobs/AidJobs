/**
 * @jest-environment node
 */

import { roleTeaser } from '../site/roleTeaser';

describe('roleTeaser', () => {
  it('returns the fallback when description is empty', () => {
    expect(roleTeaser(null, 'Fallback blurb.')).toBe('Fallback blurb.');
    expect(roleTeaser('   ', 'Fallback blurb.')).toBe('Fallback blurb.');
  });

  it('keeps a short description intact', () => {
    expect(roleTeaser('Lead the WASH team in Kenya.', 'x')).toBe('Lead the WASH team in Kenya.');
  });

  it('cuts on a sentence when possible', () => {
    const long =
      'First sentence about the role. Second sentence continues with more detail about the programme and the duty station that would otherwise overflow the panel overview limit for readers.';
    const out = roleTeaser(long, 'x', 80);
    expect(out).toBe('First sentence about the role.');
  });

  it('falls back to an ellipsis cut when there is no sentence break', () => {
    const long = 'Word '.repeat(100).trim();
    const out = roleTeaser(long, 'x', 60);
    expect(out.endsWith('…')).toBe(true);
    expect(out.length).toBeLessThanOrEqual(62);
  });
});
