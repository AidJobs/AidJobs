/**
 * @jest-environment node
 */

import { formatStatsLine, statsFromDiscovery } from '../site/publicStats';
import type { DiscoveryPageResult } from '../site/discoverySearch';

function page(partial: Partial<DiscoveryPageResult>): DiscoveryPageResult {
  return {
    items: [],
    total: 0,
    page: 1,
    size: 1,
    source: 'index',
    facets: {},
    open_count: null,
    ...partial,
  };
}

describe('statsFromDiscovery', () => {
  it('uses open_count and org facet keys', () => {
    expect(
      statsFromDiscovery(
        page({
          total: 50,
          open_count: 2100,
          facets: { org: { UNICEF: 10, Oxfam: 5, Acumen: 2 } },
        }),
      ),
    ).toEqual({ openRoles: 2100, organisations: 3 });
  });

  it('falls back to total when open_count is null', () => {
    expect(
      statsFromDiscovery(
        page({
          total: 99,
          open_count: null,
          facets: { org: { A: 1 } },
        }),
      ),
    ).toEqual({ openRoles: 99, organisations: 1 });
  });

  it('returns null without organisations', () => {
    expect(statsFromDiscovery(page({ total: 10, open_count: 10, facets: {} }))).toBeNull();
  });
});

describe('formatStatsLine', () => {
  it('formats plural catalogue line', () => {
    expect(formatStatsLine({ openRoles: 2100, organisations: 180 })).toBe(
      'Live catalogue: 2100 open roles across 180 organisations.',
    );
  });
});
