/** @jest-environment node */

import fs from 'fs';
import path from 'path';

const root = path.join(__dirname, '..', '..');

describe('homepage initial jobs (UX-17 Phase 2)', () => {
  it('page embeds a JSON seed and does not pass RawJob[] to PublicSite', () => {
    const page = fs.readFileSync(path.join(root, 'app/(site)/page.tsx'), 'utf8');
    expect(page).toContain('InitialJobsScript');
    expect(page).toContain('InitialJobsSeoList');
    expect(page).not.toMatch(/initialJobs=\{/);
    expect(page).toContain('hasInitialJobs');
    expect(page).toContain('seoJobList');
    expect(page).toContain('openCount');
    expect(page).toContain('InitialJobsClosingSoon');
    expect(page).toContain('closingFallback');
  });

  it('PublicSite reads the seed from the DOM and guards first paint', () => {
    const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');
    expect(site).toContain('readInitialJobsFromDom');
    expect(site).not.toMatch(/initialJobs:/);
    expect(site).toContain('seoJobList');
    expect(site).toContain('openCount');
    expect(site).toContain('closingFallback');
    expect(site).toContain('useLayoutEffect');
    expect(site).toContain('seedingInitialJobs');
    expect(site).toContain('openRoleCount');
  });

  it('site.css does not hide collapsed menu children for width flash guard', () => {
    const css = fs.readFileSync(path.join(root, 'components/site/site.css'), 'utf8');
    expect(css).not.toMatch(
      /\.aj-root\[data-menu=['']collapsed['']\]:not\(\[data-ready\]\)\s+\.aj-menu\s*>\s*\*[\s\S]*visibility:\s*hidden/,
    );
    expect(css).not.toMatch(/\.aj-root\[data-menu=['']collapsed['']\]:not\(\[data-ready\]\)\s+\.aj-menu/);
  });
});