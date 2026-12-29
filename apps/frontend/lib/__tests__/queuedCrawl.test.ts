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

  function open(id: string | null = 'src-1') {
    const queued = createQueuedRefresh(refresh);
    queued.setOpenSource(id);
    return queued;
  }

  it('waits longer than the crawl program polls, at about 20 and 45 seconds', () => {
    expect([...QUEUED_REFRESH_DELAYS_MS]).toEqual([20_000, 45_000]);
  });

  it('refreshes the open details at 20 and 45 seconds, then stops', () => {
    const queued = open();
    expect(queued.schedule('src-1')).toBe(true);
    jest.advanceTimersByTime(19_999);
    expect(refresh).not.toHaveBeenCalled();
    jest.advanceTimersByTime(1);
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(refresh).toHaveBeenLastCalledWith('src-1');
    jest.advanceTimersByTime(24_999);
    expect(refresh).toHaveBeenCalledTimes(1);
    jest.advanceTimersByTime(1);
    expect(refresh).toHaveBeenCalledTimes(2);
    jest.advanceTimersByTime(120_000);
    expect(refresh).toHaveBeenCalledTimes(2);
    expect(jest.getTimerCount()).toBe(0);
  });

  it('schedules nothing when the details are closed or show another source', () => {
    expect(open(null).schedule('src-1')).toBe(false);
    expect(open('src-2').schedule('src-1')).toBe(false);
    expect(jest.getTimerCount()).toBe(0);
    jest.advanceTimersByTime(60_000);
    expect(refresh).not.toHaveBeenCalled();
  });

  it.each([
    ['close or unmount', null],
    ['switch to another source', 'src-2'],
  ])('drops the pending refreshes on %s', (_name, next) => {
    const queued = open();
    queued.schedule('src-1');
    jest.advanceTimersByTime(20_000);
    queued.setOpenSource(next);
    expect(jest.getTimerCount()).toBe(0);
    jest.advanceTimersByTime(60_000);
    expect(refresh).toHaveBeenCalledTimes(1);
  });

  it('keeps the pending refreshes while the same source stays open', () => {
    const queued = open();
    queued.schedule('src-1');
    queued.setOpenSource('src-1');
    expect(jest.getTimerCount()).toBe(2);
  });

  it('replaces earlier refreshes with those of a new queued action', () => {
    const queued = open();
    queued.schedule('src-1');
    jest.advanceTimersByTime(10_000);
    queued.schedule('src-1');
    expect(jest.getTimerCount()).toBe(2);
    jest.advanceTimersByTime(10_000);
    expect(refresh).not.toHaveBeenCalled();
    jest.advanceTimersByTime(35_000);
    expect(refresh).toHaveBeenCalledTimes(2);
  });

  it('clears earlier refreshes even when the new queued action is for a closed source', () => {
    const queued = open();
    queued.schedule('src-1');
    expect(queued.schedule('src-2')).toBe(false);
    expect(jest.getTimerCount()).toBe(0);
  });

  it('schedules nothing after the page is unmounted', () => {
    const queued = open();
    queued.setOpenSource(null);
    expect(queued.schedule('src-1')).toBe(false);
    expect(jest.getTimerCount()).toBe(0);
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
    expect(branch).toContain('fetchSources();');
    expect(branch).toContain('if (queuedRefresh.schedule(id)) {');
    expect(branch).toContain('await refreshCrawlDetails(id, false);');
    // Role all keeps its two short refreshes.
    const rest = body.slice(existing);
    expect(rest).toContain('}, 500);');
    expect(rest).toContain('}, 1500);');
  });

  it('tells the helper which details are open and clears it on close, switch and unmount', () => {
    expect(page).toMatch(/createQueuedRefresh\(\(sourceId\) => \{?\s*(void )?refreshCrawlDetails\(sourceId, true\)/);
    expect(page).toMatch(
      /useEffect\(\(\) => \{\s*queuedRefresh\.setOpenSource\(showCrawlDetails \? selectedSourceForDetails\?\.id \?\? null : null\);\s*return \(\) => queuedRefresh\.setOpenSource\(null\);\s*\}, \[queuedRefresh, showCrawlDetails, selectedSourceForDetails\?\.id\]\);/
    );
  });

  it('the crawl page has no Run due sources button and its proxy is gone', () => {
    const crawl = read('app/admin/crawl/page.tsx');
    expect(crawl).not.toMatch(/run_due|Run due|runningDue|handleRunDue|setRunningDue/);
    expect(crawl).toContain('Refresh status');
    expect(fs.existsSync(path.join(FRONTEND_ROOT, 'app/api/admin/crawl/run_due/route.ts'))).toBe(false);
  });
});
