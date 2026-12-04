/**
 * @jest-environment node
 */

import { descriptionBlocks, isDescriptionHeading } from '../site/jobDescriptionBlocks';

describe('isDescriptionHeading', () => {
  it('recognises common JD section labels', () => {
    expect(isDescriptionHeading('Responsibilities')).toBe(true);
    expect(isDescriptionHeading('How to apply:')).toBe(true);
    expect(isDescriptionHeading('KEY REQUIREMENTS')).toBe(true);
  });

  it('rejects ordinary sentences', () => {
    expect(
      isDescriptionHeading(
        'You will lead the WASH portfolio across three districts and mentor partners every week.',
      ),
    ).toBe(false);
  });
});

describe('descriptionBlocks', () => {
  it('marks section heads and keeps body paragraphs', () => {
    const raw = [
      'UNICEF works for children.',
      '',
      'Responsibilities',
      'Lead the AI partnerships workstream.',
      'Coordinate with ministries.',
      '',
      'How to apply:',
      'Submit via the UNICEF careers site.',
    ].join('\n');
    const blocks = descriptionBlocks(raw);
    expect(blocks.some((b) => b.kind === 'heading' && /Responsibilities/i.test(b.text))).toBe(true);
    expect(blocks.some((b) => b.kind === 'heading' && /How to apply/i.test(b.text))).toBe(true);
    expect(blocks.some((b) => b.kind === 'para' && /Lead the AI/i.test(b.text))).toBe(true);
  });
});
