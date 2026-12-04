/**
 * @jest-environment node
 */

import {
  isOrgBoilerplate,
  purposeFromDescription,
  roleDecisionBlurb,
} from '../site/roleDecisionBlurb';

describe('isOrgBoilerplate', () => {
  it('flags About us and org-name mission openers', () => {
    expect(isOrgBoilerplate('About us. We do great work worldwide.', 'Plan International')).toBe(
      true,
    );
    expect(
      isOrgBoilerplate(
        'Plan International is an international organisation committed to children\'s rights and equality for girls across the world.',
        'Plan International',
      ),
    ).toBe(true);
  });

  it('keeps role-purpose paragraphs', () => {
    expect(
      isOrgBoilerplate(
        'You will lead the youth and gender portfolio across three districts, mentoring partners and reporting to the Country Director.',
        'Plan International',
      ),
    ).toBe(false);
  });
});

describe('purposeFromDescription', () => {
  it('skips org boilerplate and takes the purpose paragraph', () => {
    const desc = [
      'Plan International is an international organisation committed to children\'s rights and equality for girls.',
      '',
      'You will lead the U-RISE programme in Bulawayo, coordinating partners and mentoring youth advocates.',
    ].join('\n\n');
    const out = purposeFromDescription(desc, 'Plan International');
    expect(out).toMatch(/You will lead the U-RISE/i);
    expect(out).not.toMatch(/international organisation committed/i);
  });

  it('returns null when empty', () => {
    expect(purposeFromDescription(null, 'X')).toBeNull();
    expect(purposeFromDescription('  ', 'X')).toBeNull();
  });
});

describe('roleDecisionBlurb', () => {
  it('puts salary first when present, then purpose', () => {
    const out = roleDecisionBlurb(
      {
        title: 'Officer',
        org: 'Acme',
        salary_range_text: 'USD 4,000–5,000 / month',
        description: 'About us. We are great.\n\nYou will manage the WASH portfolio in Nairobi.',
      },
      'Fallback.',
    );
    expect(out.startsWith('USD 4,000–5,000 / month')).toBe(true);
    expect(out).toMatch(/You will manage the WASH/i);
    expect(out).not.toMatch(/About us/i);
  });

  it('uses the fallback when there is no salary and no purpose', () => {
    expect(
      roleDecisionBlurb({ title: 'T', org: 'O', description: null, salary_range_text: null }, 'Fallback blurb.'),
    ).toBe('Fallback blurb.');
  });

  it('does not invent content from title alone when description is empty but salary exists', () => {
    const out = roleDecisionBlurb(
      { title: 'Lead', org: 'Org', salary_range_text: 'EUR 50k', description: '' },
      'Fallback.',
    );
    expect(out).toBe('EUR 50k');
  });
});
