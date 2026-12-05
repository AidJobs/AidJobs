/**
 * @jest-environment node
 */

import {
  CONTACT_AVAILABLE_ON_JOB_LINK,
  CONTACT_REMOVED_LEGACY,
  presentContactPlaceholder,
} from '../site/presentContactPlaceholder';

describe('presentContactPlaceholder', () => {
  it('rewrites the legacy negative marker to the positive phrase', () => {
    const raw = `Please email ${CONTACT_REMOVED_LEGACY} if you have trouble applying.`;
    expect(presentContactPlaceholder(raw)).toBe(
      `Please email ${CONTACT_AVAILABLE_ON_JOB_LINK} if you have trouble applying.`,
    );
  });

  it('leaves already-positive text unchanged', () => {
    const raw = `Please email ${CONTACT_AVAILABLE_ON_JOB_LINK}.`;
    expect(presentContactPlaceholder(raw)).toBe(raw);
  });
});
