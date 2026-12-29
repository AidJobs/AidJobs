import { describe, it, expect, jest, beforeEach, afterEach } from '@jest/globals';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';

// S-5: a queued crawl-now or enrich on the admin Sources page is answered once and does not
// also run the role-all handling.
const mockRouter = { push: jest.fn() };
jest.mock('next/navigation', () => ({ useRouter: () => mockRouter }));

const mockToasts: { kind: string; message: string }[] = [];
jest.mock('sonner', () => {
  const record = (kind: string) => (message: string) => {
    mockToasts.push({ kind, message });
  };
  return {
    toast: Object.assign(record('toast'), {
      success: record('success'),
      error: record('error'),
      info: record('info'),
      warning: record('warning'),
    }),
  };
});

import AdminSourcesPage from '../admin/sources/page';

const SOURCE = {
  id: 'src-1',
  org_name: 'Example',
  careers_url: 'https://jobs.unicef.org/jobs/search',
  source_type: 'html',
  org_type: 'un',
  status: 'active',
  crawl_frequency_days: 1,
  next_run_at: null,
  last_crawled_at: null,
  last_crawl_status: null,
  last_crawl_message: null,
  parser_hint: null,
  time_window: null,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
};

const QUEUED = {
  status: 'ok',
  message: 'Queued for Example; the crawl program runs it',
  data: { crawl_run_id: null, started: false, queued: true, request_id: 7 },
};
const STARTED = {
  status: 'ok',
  message: 'Started for Example',
  data: { crawl_run_id: 'run-1', started: true },
};

let container: HTMLDivElement;
let root: Root;
let calls: string[];
let answer: unknown;
const realFetch = globalThis.fetch;
const realConfirm = window.confirm;

function reply(body: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
    text: async () => JSON.stringify(body),
  };
}

async function settle() {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 20));
  });
}

beforeEach(async () => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  calls = [];
  mockToasts.length = 0;
  window.confirm = () => true;
  globalThis.fetch = jest.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    calls.push(url);
    if (url.startsWith('/api/admin/sources?')) {
      return reply({ status: 'ok', data: { items: [SOURCE], total: 1 } });
    }
    if (url === '/api/admin/crawl/run' || url === '/api/admin/crawl/enrich_blank') return reply(answer);
    return reply({ status: 'ok', data: {} });
  }) as unknown as typeof fetch;
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => {
    root.render(<AdminSourcesPage />);
  });
  await settle();
});

afterEach(async () => {
  await act(async () => {
    root.unmount();
  });
  container.remove();
  globalThis.fetch = realFetch;
  window.confirm = realConfirm;
});

async function press(title: string) {
  const button = container.querySelector<HTMLButtonElement>(`button[title="${title}"]`);
  if (!button) throw new Error(`no ${title} button`);
  calls = [];
  await act(async () => {
    button.dispatchEvent(new MouseEvent('click', { bubbles: true }));
  });
  await settle();
  return {
    lists: calls.filter((url) => url.startsWith('/api/admin/sources?')).length,
    success: mockToasts.filter((t) => t.kind === 'success').map((t) => t.message),
    errors: mockToasts.filter((t) => t.kind === 'error').map((t) => t.message),
  };
}

describe.each([
  ['Run crawl now', '/api/admin/crawl/run'],
  ['Enrich blank descriptions (cap 3)', '/api/admin/crawl/enrich_blank'],
])('%s', (title, route) => {
  it('shows a queued answer once and refreshes the list once', async () => {
    answer = QUEUED;
    const seen = await press(title);
    expect(calls[0]).toBe(route);
    expect(seen).toEqual({ lists: 1, success: [QUEUED.message], errors: [] });
  });

  it('still handles a started answer as before', async () => {
    answer = STARTED;
    const seen = await press(title);
    expect(calls[0]).toBe(route);
    expect(seen).toEqual({ lists: 1, success: [STARTED.message], errors: [] });
  });
});
