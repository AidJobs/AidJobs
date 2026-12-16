/**
 * @jest-environment node
 */
import { isD7MarkupReady, resolveJobPostingDates } from '../site/jobPostingDates';
import type { JobPostingDateFields } from '../site/jobPostingDates';

function fields(over: Partial<JobPostingDateFields> = {}): JobPostingDateFields {
  return {
    posted_on: null,
    first_seen_at: null,
    date_posted: null,
    valid_through: null,
    deadline: null,
    working_end_at: null,
    ...over,
  };
}

describe('isD7MarkupReady', () => {
  it('is true only for a non-empty first_seen_at string', () => {
    expect(isD7MarkupReady({ first_seen_at: '2026-11-02T00:00:00+00:00' })).toBe(true);
    expect(isD7MarkupReady({ first_seen_at: '2026-11-02' })).toBe(true);
    expect(isD7MarkupReady({ first_seen_at: null })).toBe(false);
    expect(isD7MarkupReady({ first_seen_at: '' })).toBe(false);
    expect(isD7MarkupReady({ first_seen_at: '   ' })).toBe(false);
  });
});

describe('resolveJobPostingDates', () => {
  it('uses posted_on for visible Posted and datePosted; deadline for validThrough', () => {
    const d = resolveJobPostingDates(
      fields({
        posted_on: '2026-11-01',
        deadline: '2026-12-31',
        date_posted: '2026-11-01',
        valid_through: '2026-12-31',
        first_seen_at: null,
      }),
    );
    expect(d.visiblePosting).toEqual({ kind: 'posted', iso: '2026-11-01' });
    expect(d.datePosted).toBe('2026-11-01');
    expect(d.validThroughDate).toBe('2026-12-31');
    expect(d.validThroughFromWorkingEnd).toBe(false);
  });

  it('with posted_on and no deadline, uses valid_through only when D7 ready', () => {
    const withoutD7 = resolveJobPostingDates(
      fields({
        posted_on: '2026-11-01',
        date_posted: '2026-11-01',
        valid_through: '2027-01-01',
        working_end_at: '2027-01-01',
        first_seen_at: null,
      }),
    );
    expect(withoutD7.datePosted).toBe('2026-11-01');
    expect(withoutD7.validThroughDate).toBeNull();
    expect(withoutD7.validThroughFromWorkingEnd).toBe(false);

    const withD7 = resolveJobPostingDates(
      fields({
        posted_on: '2026-11-01',
        date_posted: '2026-11-01',
        valid_through: '2027-01-01',
        working_end_at: '2027-01-01',
        first_seen_at: '2026-11-02T00:00:00+00:00',
      }),
    );
    expect(withD7.validThroughDate).toBe('2027-01-01');
    expect(withD7.validThroughFromWorkingEnd).toBe(true);
  });

  it('without posted_on and D7 ready: First seen from date_posted', () => {
    const d = resolveJobPostingDates(
      fields({
        first_seen_at: '2026-11-02T12:00:00+00:00',
        date_posted: '2026-11-02',
        valid_through: '2027-01-01',
        working_end_at: '2027-01-01',
      }),
    );
    expect(d.visiblePosting).toEqual({ kind: 'first_seen', iso: '2026-11-02' });
    expect(d.datePosted).toBe('2026-11-02');
    expect(d.validThroughDate).toBe('2027-01-01');
    expect(d.validThroughFromWorkingEnd).toBe(true);
  });

  it('without posted_on and D7 not ready: no first-seen line and no datePosted fallback', () => {
    const d = resolveJobPostingDates(
      fields({
        first_seen_at: null,
        date_posted: '2026-11-02',
        valid_through: '2027-01-01',
        working_end_at: '2027-01-01',
      }),
    );
    expect(d.visiblePosting).toBeNull();
    expect(d.datePosted).toBeNull();
    expect(d.validThroughDate).toBeNull();
  });

  it('does not invent dates from blank or malformed strings', () => {
    const d = resolveJobPostingDates(
      fields({
        posted_on: '  ',
        first_seen_at: '2026-11-02',
        date_posted: 'not-a-date',
        valid_through: '',
        working_end_at: '2027-01-01',
      }),
    );
    expect(d.visiblePosting).toBeNull();
    expect(d.datePosted).toBeNull();
    expect(d.validThroughDate).toBe('2027-01-01');
    expect(d.validThroughFromWorkingEnd).toBe(true);
  });

  it('deadline wins over working end for validThrough', () => {
    const d = resolveJobPostingDates(
      fields({
        posted_on: '2026-11-01',
        first_seen_at: '2026-11-02',
        deadline: '2026-12-15',
        valid_through: '2026-12-15',
        working_end_at: '2027-01-01',
      }),
    );
    expect(d.validThroughDate).toBe('2026-12-15');
    expect(d.validThroughFromWorkingEnd).toBe(false);
  });
});
