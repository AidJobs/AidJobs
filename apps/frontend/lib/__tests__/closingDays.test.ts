import { soonDayGroupsFromFacets } from '../site/closingDays';

describe('soonDayGroupsFromFacets', () => {
  it('keeps only visitor-soon calendar days and sorts by daysLeft', () => {
    const groups = soonDayGroupsFromFacets(
      {
        '2026-12-08': 5, // past
        '2026-12-09': 87,
        '2026-12-10': 75,
        '2026-12-19': 10, // day 10 inclusive
        '2026-12-20': 3, // beyond SOON_DAYS=10
      },
      '2026-12-09',
      10,
    );
    expect(groups.map((g) => g.date)).toEqual([
      '2026-12-09',
      '2026-12-10',
      '2026-12-19',
    ]);
    expect(groups[0]).toEqual({ date: '2026-12-09', count: 87, daysLeft: 0 });
    expect(groups[2].daysLeft).toBe(10);
  });

  it('returns empty for missing facet', () => {
    expect(soonDayGroupsFromFacets(undefined, '2026-12-09')).toEqual([]);
  });
});
