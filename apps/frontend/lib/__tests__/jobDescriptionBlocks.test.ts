/**
 * @jest-environment node
 */

import { descriptionBlocks, isDescriptionHeading } from '../site/jobDescriptionBlocks';

describe('isDescriptionHeading', () => {
  it('recognises common JD section labels', () => {
    expect(isDescriptionHeading('Responsibilities')).toBe(true);
    expect(isDescriptionHeading('How to apply:')).toBe(true);
    expect(isDescriptionHeading('KEY REQUIREMENTS')).toBe(true);
    expect(isDescriptionHeading('The Role')).toBe(true);
    expect(isDescriptionHeading('Location')).toBe(true);
    expect(isDescriptionHeading('Contract type')).toBe(true);
    expect(isDescriptionHeading('Apply by date')).toBe(true);
    expect(isDescriptionHeading('Closing date')).toBe(true);
    expect(isDescriptionHeading('Essential information')).toBe(true);
    expect(isDescriptionHeading('Safeguarding statements')).toBe(true);
    expect(isDescriptionHeading('Person Specification')).toBe(true);
  });

  it('rejects ordinary sentences', () => {
    expect(
      isDescriptionHeading(
        'You will lead the WASH portfolio across three districts and mentor partners every week.',
      ),
    ).toBe(false);
    expect(
      isDescriptionHeading(
        'If you experience any difficulties with submitting your application, please email support.',
      ),
    ).toBe(false);
  });
});

describe('descriptionBlocks', () => {
  it('marks section heads and keeps body paragraphs', () => {
    const raw = [
      'UNICEF works for children.',
      '',
      'The Role',
      'Lead the AI partnerships workstream.',
      '',
      'Essential information',
      'Must have five years of experience.',
      '',
      'Closing date',
      '4 December 2026',
      '',
      'How to apply:',
      'Submit via the UNICEF careers site.',
    ].join('\n');
    const blocks = descriptionBlocks(raw);
    expect(blocks.some((b) => b.kind === 'heading' && /The Role/i.test(b.text))).toBe(true);
    expect(blocks.some((b) => b.kind === 'heading' && /Essential information/i.test(b.text))).toBe(
      true,
    );
    expect(blocks.some((b) => b.kind === 'heading' && /Closing date/i.test(b.text))).toBe(true);
    expect(blocks.some((b) => b.kind === 'heading' && /How to apply/i.test(b.text))).toBe(true);
    expect(blocks.some((b) => b.kind === 'para' && /Lead the AI/i.test(b.text))).toBe(true);
  });
});
