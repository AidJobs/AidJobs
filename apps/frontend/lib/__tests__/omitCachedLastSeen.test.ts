/** @jest-environment node */

import { omitCachedLastSeenAt } from '../site/omitCachedLastSeen';
import { toRawJob } from '../site/toRawJob';

describe('omitCachedLastSeenAt', () => {
  it('drops last_seen_at and keeps the other card fields', () => {
    const row = omitCachedLastSeenAt({
      id: '1',
      title: 'Officer',
      last_seen_at: '2026-12-01T12:00:00+00:00',
    });
    expect(row).toEqual({ id: '1', title: 'Officer' });
    expect(JSON.stringify(row)).not.toContain('last_seen_at');
  });

  it('live toRawJob still maps last_seen_at for client freshness', () => {
    const job = toRawJob({
      id: '1',
      title: 'Officer',
      org_name: 'Org',
      apply_url: 'https://example.org/apply',
      last_seen_at: '2026-12-01T12:00:00+00:00',
    });
    expect(job?.last_seen_at).toBe('2026-12-01T12:00:00+00:00');
  });
});
