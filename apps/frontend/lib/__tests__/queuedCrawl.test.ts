/**
 * @jest-environment node
 *
 * S-5: admin crawl-now and enrich answered as queued, and the crawl page without run-due.
 */
import fs from 'node:fs';
import path from 'node:path';
import {
  QUEUED_REFRESH_DELAYS_MS,
  createQueuedRefresh,
  queuedCrawlMessage,
} from '@/lib/admin/queuedCrawl';

const FRONTEND_ROOT = path.resolve(__dirname, '../..');
const read = (file: string) => fs.readFileSync(path.join(FRONTEND_ROOT, file), 'utf8');

const QUEUED = {
  status: 'ok',
  message: 'Crawl queued for Example; the crawl program runs it',
  data: { crawl_run_id: null, started: false, queued: true, request_id: 7 },
};

describe('queuedCrawlMessage', () => {
  it("returns the backend's message for a queued answer", () => {
    expect(queuedCrawlMessage(QUEUED)).toBe(QUEUED.message);
    const again = { ...QUEUED, message: 'Blank-desc enrich already queued for Example' };
    expect(queuedCrawlMessage(again)).toBe(again.message);
  });

  it('has a fallback when a queued answer carries no message', () => {
    expect(queuedCrawlMessage({ ...QUEUED, message: '' })).toMatch(/queued/i);
    expect(queuedCrawlMessage({ status: 'ok', data: { queued: true } })).toMatch(/queued/i);
  });

  it.each([
    ['a started run (role all)', { status: 'ok', message: 'Crawl started for Example', data: { crawl_run_id: 'r1', started: true } }],
    ['a joined run (role all)', { status: 'ok', message: 'Crawl already running for Example', data: { crawl_run_id: 'r1', started: false } }],
    ['a locked source', { status: 'warn', message: 'Source already locked', data: { crawl_run_id: null, started: false } }],
    ['queued false', { status: 'ok', message: 'x', data: { queued: false } }],
    ['a count in queued', { status: 'ok', data: { queued: 2 } }],
    ['no data', { status: 'ok', message: 'x' }],
    ['nothing', null],
  ])('leaves %s to the existing handling', (_name, answer) => {
    expect(queuedCrawlMessage(answer)).toBeNull();
  });
});

describe('createQueuedRefresh', () => {
  const refresh = jest.fn();

  beforeEach(() => {
    jest.useFakeTimers();
    refresh.mockReset();
  });
  afterEach(() => {
    jest.useRealTimers();
  });

  function mounted() {
    const queued = createQueuedRefresh();
    queued.mount(refresh);
    return queued;
  }

  it('waits longer than the crawl program polls, at about 20 and 45 seconds', () => {
    expect([...QUEUED_REFRESH_DELAYS_MS]).toEqual([20_000, 45_000]);
  });

  it('refreshes at 20 and 45 seconds, then stops', () => {
    const queued = mounted();
    expect(queued.schedule()).toBe(true);
    jest.advanceTimersByTime(19_999);
    expect(refresh).not.toHaveBeenCalled();
    jest.advanceTimersByTime(1);
    expect(refresh).toHaveBeenCalledTimes(1);
    jest.advanceTimersByTime(24_999);
    expect(refresh).toHaveBeenCalledTimes(1);
    jest.advanceTimersByTime(1);
    expect(refresh).toHaveBeenCalledTimes(2);
    jest.advanceTimersByTime(120_000);
    expect(refresh).toHaveBeenCalledTimes(2);
    expect(jest.getTimerCount()).toBe(0);
  });

  it('drops the pending refreshes on unmount', () => {
    const queued = mounted();
    queued.schedule();
    jest.advanceTimersByTime(20_000);
    queued.unmount();
    expect(jest.getTimerCount()).toBe(0);
    jest.advanceTimersByTime(60_000);
    expect(refresh).toHaveBeenCalledTimes(1);
  });

  it('replaces earlier refreshes with those of a new queued action', () => {
    const queued = mounted();
    queued.schedule();
    jest.advanceTimersByTime(10_000);
    queued.schedule();
    expect(jest.getTimerCount()).toBe(2);
    jest.advanceTimersByTime(10_000);
    expect(refresh).not.toHaveBeenCalled();
    jest.advanceTimersByTime(35_000);
    expect(refresh).toHaveBeenCalledTimes(2);
  });

  it('schedules nothing before the page is mounted or after it is unmounted', () => {
    const queued = createQueuedRefresh();
    expect(queued.schedule()).toBe(false);
    queued.mount(refresh);
    queued.unmount();
    expect(queued.schedule()).toBe(false);
    expect(jest.getTimerCount()).toBe(0);
    jest.advanceTimersByTime(60_000);
    expect(refresh).not.toHaveBeenCalled();
  });

  it('works again after the mount, unmount and mount of StrictMode', () => {
    const queued = mounted();
    queued.unmount();
    queued.mount(refresh);
    expect(queued.schedule()).toBe(true);
    jest.advanceTimersByTime(45_000);
    expect(refresh).toHaveBeenCalledTimes(2);
  });
});

describe('admin pages after the crawler cutover', () => {
  const page = read('app/admin/sources/page.tsx');
  const handler = (name: string, next: string) => {
    const start = page.indexOf(`const ${name} = async`);
    const end = page.indexOf(`const ${next} = `, start);
    expect(start).toBeGreaterThan(-1);
    expect(end).toBeGreaterThan(start);
    return page.slice(start, end);
  };

  it.each([
    ['handleRunNow', 'openEditModal'],
    ['handleEnrichBlank', 'handleRunNow'],
  ])('%s handles a queued answer before the existing role-all handling', (name, next) => {
    const body = handler(name, next);
    const ok = body.indexOf("if (json.status === 'ok') {");
    const queued = body.indexOf('const queued = queuedCrawlMessage(json);');
    const existing = body.indexOf('if (showCrawlDetails && selectedSourceForDetails?.id === id) {');
    expect(ok).toBeGreaterThan(-1);
    expect(queued).toBeGreaterThan(ok);
    expect(existing).toBeGreaterThan(queued);
    // The whole guarded branch, up to its own closing brace.
    const branch = body.slice(queued).match(
      /^const queued = queuedCrawlMessage\(json\);\s*if \(queued !== null\) \{([\s\S]*?)\n {8}\}/
    )?.[1] ?? '';
    expect(branch).toMatch(/\n {10}return;\s*$/);
    expect(branch).toContain('toast.success(queued);');
    expect(branch).toMatch(/if \(queuedRefresh\.schedule\(\)\) \{\s*void fetchSourcesRef\.current\?\.\(\);\s*\}/);
    expect(branch).not.toContain('refreshCrawlDetails');
    // Role all keeps its two short refreshes.
    const rest = body.slice(existing);
    expect(rest).toContain('}, 500);');
    expect(rest).toContain('}, 1500);');
  });

  it('refreshes the latest sources list quietly and follows the page mount and unmount', () => {
    expect(page).toContain('const [queuedRefresh] = useState(createQueuedRefresh);');
    expect(page).toMatch(
      /useEffect\(\(\) => \{\s*queuedRefresh\.mount\(\(\) => \{\s*void fetchSourcesRef\.current\?\.\(true\);\s*\}\);\s*return \(\) => queuedRefresh\.unmount\(\);\s*\}, \[queuedRefresh\]\);/
    );
    expect(page).toMatch(
      /useLayoutEffect\(\(\) => \{\s*fetchSourcesRef\.current = fetchSources;\s*return \(\) => \{\s*fetchSourcesRef\.current = null;\s*fetchSourcesVersion\.current \+= 1;\s*\};\s*\}, \[fetchSources\]\);/
    );
    expect(page).not.toContain('setOpenSource');
  });

  it('the crawl page has no Run due sources button and its proxy is gone', () => {
    const crawl = read('app/admin/crawl/page.tsx');
    expect(crawl).not.toMatch(/run_due|Run due|runningDue|handleRunDue|setRunningDue/);
    expect(crawl).toContain('Refresh status');
    expect(fs.existsSync(path.join(FRONTEND_ROOT, 'app/api/admin/crawl/run_due/route.ts'))).toBe(false);
  });
});
