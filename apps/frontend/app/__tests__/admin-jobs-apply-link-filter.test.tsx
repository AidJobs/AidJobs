import { describe, it, expect, jest, beforeEach, afterEach } from '@jest/globals';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';

jest.mock('sonner', () => {
  const record = () => {};
  return { toast: Object.assign(record, { success: record, error: record, info: record, warning: record }) };
});
jest.mock('@/components/DataQualityBadge', () => ({ __esModule: true, default: () => null }));

import JobManagementPage from '../admin/jobs/page';

let requests: string[];
let container: HTMLDivElement;
let root: Root;

function reply(body: unknown) {
  return {
    ok: true,
    status: 200,
    statusText: '',
    json: async () => body,
    text: async () => JSON.stringify(body),
  };
}

async function fakeBackend(url: string) {
  requests.push(url);
  if (url.startsWith('/api/admin/jobs/search')) {
    return reply({
      status: 'ok',
      data: {
        items: [
          {
            id: 'dead-1',
            title: 'Closed role',
            org_name: 'Org',
            location_raw: null,
            country_iso: null,
            level_norm: null,
            deadline: null,
            apply_url: 'https://example.org/job/1',
            status: 'active',
            source_id: null,
            source: null,
            created_at: '2026-10-30T00:00:00Z',
            fetched_at: null,
            deleted_at: null,
            deleted_by: null,
            deletion_reason: null,
            data_quality_score: null,
            data_quality_issues: null,
            quality_score: null,
            quality_grade: null,
            quality_issues: null,
            needs_review: null,
            latitude: null,
            longitude: null,
            is_remote: null,
            geocoding_source: null,
            link_status: 'hard_404',
            last_checked_at: '2026-12-19T12:00:00Z',
          },
        ],
        total: 1,
        page: 1,
        size: 50,
        pages: 1,
      },
    });
  }
  return reply({ detail: 'Not found' });
}

async function wait(ms: number) {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, ms));
  });
}

beforeEach(async () => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  jest.spyOn(console, 'log').mockImplementation(() => {});
  jest.spyOn(console, 'warn').mockImplementation(() => {});
  jest.spyOn(console, 'error').mockImplementation(() => {});
  requests = [];
  global.fetch = jest.fn(fakeBackend) as unknown as typeof fetch;
  window.history.replaceState({}, '', '/admin/jobs?apply_link_dead=1');
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => {
    root.render(<JobManagementPage />);
  });
  await wait(700);
});

afterEach(async () => {
  await act(async () => root.unmount());
  container.remove();
  window.history.replaceState({}, '', '/');
  jest.restoreAllMocks();
});

describe('admin jobs Apply link dead filter', () => {
  it('pre-applies apply_link_dead from the URL and keeps it after the debounce', () => {
    const searches = requests.filter((url) => url.startsWith('/api/admin/jobs/search'));
    expect(searches.length).toBeGreaterThan(0);
    expect(searches.every((url) => url.includes('apply_link_dead=true'))).toBe(true);
    expect(container.textContent).toContain('Apply link dead');
    expect(container.textContent).toContain('Apply link status');
    expect(container.textContent).toContain('Last checked');
    expect(container.textContent).toContain('hard_404');
  });
});
