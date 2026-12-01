/**
 * @jest-environment node
 */
import { jobPath, parseJobSlugId, slugifyJobTitle, isJobId } from '../site/jobPath';

const ID = '59622800-1234-5678-9abc-def012345678';

describe('jobPath', () => {
  it('builds a slug-id path', () => {
    expect(jobPath('Child Protection Officer', ID)).toBe(
      `/jobs/child-protection-officer-${ID}`,
    );
  });

  it('slugifies titles safely', () => {
    expect(slugifyJobTitle('WASH / M&E Lead (Kenya)')).toBe('wash-m-e-lead-kenya');
    expect(slugifyJobTitle('!!!')).toBe('job');
  });

  it('parses slugId segments', () => {
    expect(parseJobSlugId(`child-protection-officer-${ID}`)).toEqual({
      slug: 'child-protection-officer',
      id: ID,
    });
    expect(parseJobSlugId('not-a-job')).toBeNull();
    expect(isJobId(ID)).toBe(true);
  });
});
