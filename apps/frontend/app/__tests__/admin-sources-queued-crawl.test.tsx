import { describe, it, expect, jest, beforeEach, afterEach } from '@jest/globals';
import { StrictMode, act } from 'react';
import { createRoot, type Root } from 'react-dom/client';

// S-5: a queued crawl-now or enrich on the admin Sources page is answered once and does not
// also run the role-all handling. The sources list is read again quietly at 20 and 45 seconds.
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

describe.each([
  ['Run crawl now'],
  ['Enrich blank descriptions (cap 3)'],
])('delayed list refresh after a queued %s', (title) => {
  type Reply = ReturnType<typeof reply>;
  type Held = { url: string; release: (body?: Reply) => Promise<void> };

  let held: Held[];
  let holdLists: boolean;
  let holdAction: boolean;
  let listName: (params: URLSearchParams) => string;
  let unmounted: boolean;
  let errors: ReturnType<typeof jest.spyOn>;
  let timeouts: ReturnType<typeof jest.spyOn>;
  let cleared: ReturnType<typeof jest.spyOn>;

  // The 20 and 45 second timers still waiting; other timers on the page are left out.
  const pendingRefreshes = () => {
    const gone = new Set<unknown>(cleared.mock.calls.map((call: unknown[]) => call[0]));
    return timeouts.mock.calls
      .map((call: unknown[], i: number) => ({ delay: call[1], id: timeouts.mock.results[i].value }))
      .filter(({ delay, id }: { delay: unknown; id: unknown }) =>
        (delay === 20_000 || delay === 45_000) && !gone.has(id))
      .map(({ delay }: { delay: unknown }) => delay);
  };

  const list = (name: string) =>
    reply({ status: 'ok', data: { items: [{ ...SOURCE, org_name: name }], total: 45 } });
  const params = (url: string) => new URL(url, 'http://localhost').searchParams;
  const lists = () => calls.filter((url) => url.startsWith('/api/admin/sources?'));
  const text = () => container.textContent ?? '';

  async function flush() {
    await act(async () => {
      for (let i = 0; i < 20; i += 1) await Promise.resolve();
    });
  }

  async function advance(ms: number) {
    await act(async () => {
      jest.advanceTimersByTime(ms);
    });
    await flush();
  }

  function hold(url: string, fallback: Reply) {
    return new Promise<Reply>((resolve) => {
      held.push({
        url,
        release: async (body) => {
          resolve(body ?? fallback);
          await flush();
        },
      });
    });
  }

  async function mount(strict = false) {
    await act(async () => {
      root.unmount();
    });
    root = createRoot(container);
    unmounted = false;
    await act(async () => {
      root.render(strict ? <StrictMode><AdminSourcesPage /></StrictMode> : <AdminSourcesPage />);
    });
    await flush();
  }

  async function unmount() {
    await act(async () => {
      root.unmount();
    });
    unmounted = true;
  }

  async function click(button: HTMLButtonElement | null | undefined) {
    if (!button) throw new Error('no button');
    await act(async () => {
      button.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });
    await flush();
  }

  async function queue() {
    calls = [];
    await click(container.querySelector<HTMLButtonElement>(`button[title="${title}"]`));
  }

  async function nextPage() {
    const next = [...container.querySelectorAll('button')].find((b) => b.textContent === 'Next');
    await click(next);
  }

  async function filter(value: string) {
    const select = container.querySelector('select');
    if (!select) throw new Error('no status filter');
    await act(async () => {
      select.value = value;
      select.dispatchEvent(new Event('change', { bubbles: true }));
    });
    await flush();
  }

  beforeEach(async () => {
    held = [];
    holdLists = false;
    holdAction = false;
    listName = (p) => `List ${p.get('status')} ${p.get('page')}`;
    mockRouter.push.mockClear();
    errors = jest.spyOn(console, 'error').mockImplementation(() => undefined);
    // The answers ignore the abort signal, so only the page's own checks can drop a late one.
    globalThis.fetch = jest.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      calls.push(url);
      if (url.startsWith('/api/admin/sources?')) {
        const body = list(listName(params(url)));
        return holdLists ? hold(url, body) : body;
      }
      if (url === '/api/admin/crawl/run' || url === '/api/admin/crawl/enrich_blank') {
        return holdAction ? hold(url, reply(QUEUED)) : reply(QUEUED);
      }
      return reply({ status: 'ok', data: {} });
    }) as unknown as typeof fetch;
    jest.useFakeTimers();
    timeouts = jest.spyOn(globalThis, 'setTimeout');
    cleared = jest.spyOn(globalThis, 'clearTimeout');
    await mount();
  });

  afterEach(async () => {
    if (!unmounted) await unmount();
    timeouts.mockRestore();
    cleared.mockRestore();
    jest.useRealTimers();
    errors.mockRestore();
  });

  it('reads the list again at 20 and 45 seconds, then stops', async () => {
    await queue();
    expect(lists()).toHaveLength(1);
    await advance(19_999);
    expect(lists()).toHaveLength(1);
    listName = () => 'After twenty';
    await advance(1);
    expect(lists()).toHaveLength(2);
    expect(text()).toContain('After twenty');
    await advance(24_999);
    expect(lists()).toHaveLength(2);
    listName = () => 'After forty-five';
    await advance(1);
    expect(lists()).toHaveLength(3);
    expect(text()).toContain('After forty-five');
    await advance(120_000);
    expect(lists()).toHaveLength(3);
  });

  it('does not flash Loading... while it refreshes', async () => {
    await queue();
    holdLists = true;
    let flashed = false;
    const observer = new MutationObserver(() => {
      if (text().includes('Loading...')) flashed = true;
    });
    observer.observe(container, { childList: true, subtree: true, characterData: true });
    await advance(20_000);
    expect(held).toHaveLength(1);
    expect(text()).not.toContain('Loading...');
    expect(text()).toContain('List active 1');
    await held[0].release(list('Refreshed'));
    observer.disconnect();
    expect(flashed).toBe(false);
    expect(text()).toContain('Refreshed');
  });

  it.each([
    ['page', () => nextPage(), 'active', '2'],
    ['filter', () => filter('all'), 'all', '1'],
  ])('keeps a %s changed in between', async (_name, change, status, page) => {
    await queue();
    await advance(5_000);
    await change();
    calls = [];
    await advance(15_000);
    expect(lists()).toHaveLength(1);
    const sent = params(lists()[0]);
    expect([sent.get('status'), sent.get('page')]).toEqual([status, page]);
    expect(text()).toContain(`List ${status} ${page}`);
  });

  it('drops a refresh that was started before a filter change', async () => {
    await queue();
    holdLists = true;
    await advance(20_000);
    expect(held).toHaveLength(1);
    holdLists = false;
    await filter('all');
    expect(text()).toContain('List all 1');
    await held[0].release(list('Stale'));
    expect(text()).toContain('List all 1');
    expect(text()).not.toContain('Stale');
  });

  it('leaves a newer load in progress alone when an older refresh ends', async () => {
    await queue();
    holdLists = true;
    await advance(20_000);
    await filter('all');
    expect(held).toHaveLength(2);
    await held[0].release(list('Stale'));
    expect(text()).toContain('Loading...');
    await held[1].release();
    expect(text()).toContain('List all 1');
  });

  it('drops a refresh overtaken while its body was being read', async () => {
    await queue();
    holdLists = true;
    await advance(20_000);
    expect(held).toHaveLength(1);
    holdLists = false;
    let finish: () => void = () => undefined;
    const body = new Promise<unknown>((resolve) => {
      finish = () => resolve({ status: 'ok', data: { items: [{ ...SOURCE, org_name: 'Stale' }], total: 45 } });
    });
    await held[0].release({ ...list('Stale'), json: () => body });
    await filter('all');
    expect(text()).toContain('List all 1');
    finish();
    await flush();
    expect(text()).toContain('List all 1');
    expect(text()).not.toContain('Stale');
  });

  it('skips a refresh while a normal load is in flight', async () => {
    await queue();
    await advance(19_000);
    holdLists = true;
    await filter('all');
    expect(held).toHaveLength(1);
    await advance(1_000);
    expect(held).toHaveLength(1);
    await held[0].release(reply({ error: 'down' }, 500));
    expect(text()).not.toContain('Loading...');
    expect(mockToasts.filter((t) => t.kind === 'error').map((t) => t.message)).toEqual(['Failed to fetch sources']);
    await advance(25_000);
    expect(held).toHaveLength(2);
    expect(params(held[1].url).get('status')).toBe('all');
    await held[1].release();
    expect(text()).toContain('List all 1');
  });

  it('uses the current filter for the reload right after the queued answer', async () => {
    holdAction = true;
    await queue();
    await filter('all');
    calls = [];
    await held[0].release();
    expect(lists()).toHaveLength(1);
    expect(params(lists()[0]).get('status')).toBe('all');
    expect(text()).toContain('List all 1');
  });

  it.each([
    ['an expired session', () => reply({}, 401)],
    ['a failure', () => reply({ error: 'down' }, 500)],
  ])('ignores %s answered to the immediate reload after unmount', async (_name, late) => {
    holdLists = true;
    await queue();
    expect(held).toHaveLength(1);
    await unmount();
    errors.mockClear();
    await held[0].release(late());
    expect(mockRouter.push).not.toHaveBeenCalled();
    expect(mockToasts.filter((t) => t.kind === 'error')).toEqual([]);
    expect(errors).not.toHaveBeenCalled();
  });

  it('clears its timers on unmount', async () => {
    await queue();
    await advance(10_000);
    expect(pendingRefreshes()).toEqual([20_000, 45_000]);
    await unmount();
    expect(pendingRefreshes()).toEqual([]);
    await advance(60_000);
    expect(lists()).toHaveLength(1);
  });

  it('schedules nothing when the queued answer arrives after unmount', async () => {
    holdAction = true;
    await queue();
    expect(held).toHaveLength(1);
    await unmount();
    await held[0].release();
    expect(pendingRefreshes()).toEqual([]);
    await advance(60_000);
    expect(lists()).toHaveLength(0);
  });

  it.each([
    ['an expired session', () => reply({}, 401)],
    ['a failure', () => reply({ error: 'down' }, 500)],
  ])('ignores %s answered to a refresh after unmount', async (_name, late) => {
    await queue();
    holdLists = true;
    await advance(20_000);
    expect(held).toHaveLength(1);
    await unmount();
    errors.mockClear();
    await held[0].release(late());
    expect(mockRouter.push).not.toHaveBeenCalled();
    expect(mockToasts.filter((t) => t.kind === 'error')).toEqual([]);
    expect(errors).not.toHaveBeenCalled();
  });

  it('keeps the current list when a refresh fails', async () => {
    await queue();
    holdLists = true;
    await advance(20_000);
    expect(held).toHaveLength(1);
    await held[0].release(reply({ error: 'down' }, 500));
    expect(text()).toContain('List active 1');
    expect(mockToasts.filter((t) => t.kind === 'error')).toEqual([]);
  });

  it('still refreshes after the StrictMode double mount', async () => {
    await mount(true);
    expect(text()).toContain('List active 1');
    await queue();
    expect(lists()).toHaveLength(1);
    await advance(45_000);
    expect(lists()).toHaveLength(3);
  });
});

describe('AdminSourcesPage lasting pause', () => {
  async function mountWith(source: Record<string, unknown>) {
    await act(async () => {
      root.unmount();
    });
    root = createRoot(container);
    globalThis.fetch = jest.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push(url);
      if (url.startsWith('/api/admin/sources?')) {
        return reply({ status: 'ok', data: { items: [source], total: 1 } });
      }
      if (init?.method === 'PATCH') {
        return reply({ status: 'ok', data: source });
      }
      return reply({ status: 'ok', data: {} });
    }) as unknown as typeof fetch;
    await act(async () => {
      root.render(<AdminSourcesPage />);
    });
    await settle();
  }

  it('pauses an active source as a lasting pause', async () => {
    await mountWith(SOURCE);
    const button = container.querySelector<HTMLButtonElement>('button[title="Pause"]');
    if (!button) throw new Error('no Pause button');
    await act(async () => {
      button.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });
    await settle();
    const patch = (globalThis.fetch as jest.Mock).mock.calls.find(
      (call) => (call[1] as RequestInit | undefined)?.method === 'PATCH');
    expect(JSON.parse(String((patch?.[1] as RequestInit).body))).toEqual({ status: 'paused' });
    expect(mockToasts.some((t) => t.message.includes('lasting-paused'))).toBe(true);
  });

  it('offers Lasting pause on an already paused source and does not resume it', async () => {
    await mountWith({ ...SOURCE, status: 'paused', lasting_pause: false });
    expect(container.textContent).toContain('paused (auto-pause)');
    const lasting = container.querySelector<HTMLButtonElement>('button[title="Lasting pause"]');
    if (!lasting) throw new Error('no Lasting pause button');
    await act(async () => {
      lasting.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });
    await settle();
    const patch = (globalThis.fetch as jest.Mock).mock.calls.find(
      (call) => (call[1] as RequestInit | undefined)?.method === 'PATCH');
    expect(JSON.parse(String((patch?.[1] as RequestInit).body))).toEqual({ lasting_pause: true });
  });
});
