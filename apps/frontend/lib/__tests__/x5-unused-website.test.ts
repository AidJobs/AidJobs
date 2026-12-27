/**
 * @jest-environment node
 *
 * X-5: unused website pieces stay deleted; the flags and the root package files the builds need stay.
 */
import fs from 'node:fs';
import path from 'node:path';

const FRONTEND_ROOT = path.resolve(__dirname, '../..');
const REPO_ROOT = path.resolve(FRONTEND_ROOT, '../..');

const DELETED_FILES = [
  'components/AdminTopBar.tsx',
  'components/AdminViewContext.tsx',
  'components/JobInspector.tsx',
  'components/Toast.tsx',
  'components/site/InitialJobsSeoList.tsx',
  'hooks/usePerformanceMonitor.ts',
  'lib/shortlist.ts',
  'lib/site/roleTeaser.ts',
];

const DELETED_ADMIN_PROXIES = [
  'crawl/analytics/overview',
  'crawl/cleanup_expired',
  'crawl/delete-jobs-by-org',
  'crawl/run-migration',
  'domain_policies/[host]',
  'jobs/diagnose/[job_id]',
  'jobs/diagnose/search-vs-db',
  'link-validation/stats',
  'link-validation/validate',
  'link-validation/validate-job/[job_id]',
  'observability/test',
];

describe('X-5 unused website pieces', () => {
  it.each(DELETED_FILES)('%s stays deleted', (file) => {
    expect(fs.existsSync(path.join(FRONTEND_ROOT, file))).toBe(false);
  });

  it.each(DELETED_ADMIN_PROXIES)('the uncalled admin proxy %s stays deleted', (route) => {
    expect(fs.existsSync(path.join(FRONTEND_ROOT, 'app/api/admin', route, 'route.ts'))).toBe(false);
  });

  it('the admin Jobs page has no Backfill button and calls no backfill route', () => {
    const page = fs.readFileSync(path.join(FRONTEND_ROOT, 'app/admin/jobs/page.tsx'), 'utf8');
    expect(page).not.toMatch(/backfill/i);
  });

  it('packages/ is gone from the repository, the workspaces and the lock file', () => {
    expect(fs.existsSync(path.join(REPO_ROOT, 'packages'))).toBe(false);
    const pkg = JSON.parse(fs.readFileSync(path.join(REPO_ROOT, 'package.json'), 'utf8'));
    expect(pkg.workspaces).toEqual(['apps/*']);
    const lock = JSON.parse(fs.readFileSync(path.join(REPO_ROOT, 'package-lock.json'), 'utf8'));
    expect(lock.packages[''].workspaces).toEqual(['apps/*']);
    const stale = Object.entries(lock.packages as Record<string, { resolved?: string }>)
      .filter(([key, entry]) => key.startsWith('packages/') || entry.resolved?.startsWith('packages/'))
      .map(([key]) => key);
    expect(stale).toEqual([]);
  });

  it('keeps every public flag (Flag.tsx builds /flags/<ISO>.svg at run time)', () => {
    const flags = fs.readdirSync(path.join(FRONTEND_ROOT, 'public/flags')).filter((f) => f.endsWith('.svg'));
    expect(flags.length).toBe(265);
  });
});
