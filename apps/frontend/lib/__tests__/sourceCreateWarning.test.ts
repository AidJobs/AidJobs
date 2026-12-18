import { describe, expect, it } from '@jest/globals';
import { warningFromCreateResponse } from '../sourceCreateWarning';

describe('warningFromCreateResponse (T2-07)', () => {
  it('returns null when there is no warning (first source for org)', () => {
    expect(
      warningFromCreateResponse({
        status: 'ok',
        message: 'Source added as pending',
        data: { id: '1' },
      })
    ).toBeNull();
  });

  it('returns the warning text when the API soft-warns about existing sources', () => {
    const warning =
      'This organisation already has 1 source(s): Oxfam (https://a.example/jobs)';
    expect(
      warningFromCreateResponse({
        status: 'ok',
        message: 'Source added as pending',
        warning,
        data: {
          id: '2',
          existing_sources: [{ id: '1', org_name: 'Oxfam' }],
        },
      })
    ).toBe(warning);
  });

  it('ignores blank warning strings', () => {
    expect(warningFromCreateResponse({ status: 'ok', warning: '   ' })).toBeNull();
  });
});
