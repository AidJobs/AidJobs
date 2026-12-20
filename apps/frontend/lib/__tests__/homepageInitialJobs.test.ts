/** @jest-environment node */

import fs from 'fs';
import path from 'path';

const root = path.join(__dirname, '..', '..');

describe('homepage initial jobs (UX-17 Phase 2 / UX-11 PR 3)', () => {
  it('page embeds a discovery seed and does not pass RawJob[] to PublicSite', () => {
    const page = fs.readFileSync(path.join(root, 'app/(site)/page.tsx'), 'utf8');
    expect(page).toContain('InitialJobsScript');
    expect(page).not.toContain('InitialJobsSeoList');
    expect(page).not.toMatch(/initialJobs=\{/);
    expect(page).toContain('hasInitialJobs');
    expect(page).toContain('initialSeed');
    expect(page).not.toContain('seoJobList');
    expect(page).toContain('openCount');
    expect(page).toContain('InitialJobsClosingSoon');
    expect(page).toContain('closingFallback');
    expect(page).toContain('searchDiscoveryPage');
    expect(page).toContain('slimSeedFacetsForEmbed');
    expect(page).not.toContain('facet_skip');
  });

  it('ISR seed embedding omits the title facet via slimSeedFacetsForEmbed', () => {
    const seedLib = fs.readFileSync(path.join(root, 'lib/site/initialJobsSeed.ts'), 'utf8');
    expect(seedLib).toContain('slimSeedFacetsForEmbed');
    expect(seedLib).toMatch(/_omitTitle|title:\s*_omit/);
    const page = fs.readFileSync(path.join(root, 'app/(site)/page.tsx'), 'utf8');
    expect(page).toContain('facets: slimSeedFacetsForEmbed(home.facets)');
  });

  it('PublicSite uses discovery list (seed via hook) and guards first paint', () => {
    const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');
    expect(site).toContain('useDiscoveryList');
    expect(site).not.toMatch(/initialJobs:/);
    expect(site).toContain('initialSeed');
    expect(site).not.toContain('seoJobList');
    expect(site).toContain('openCount');
    expect(site).toContain('closingFallback');
    // One crawlable JobRow list; progressive first JobRows remain for non-seed paints (TBT).
    expect(site).not.toContain('data-seo-parked');
    expect(site).not.toContain('showSeoIsland');
    expect(site).toMatch(/href=\{jobPath\(job\.title,\s*job\.id\)\}/);
    expect(site).toContain('orgCatalogCount');
    expect(site).toContain('aj-interactive-list');
    expect(site).toContain('INTERACTIVE_LIST_FIRST');
    expect(site).toContain('visibleList');
    expect(site).toContain('expandedListKey');
    expect(site).toContain('scheduleIdle');
    // Idle deferral lives in scheduleIdle (typeof check — not `'…' in window`).
    expect(site).not.toContain("'requestIdleCallback' in window");
    expect(site).not.toContain('seedingInitialJobs');
    expect(site).toContain("load === 'ready'");
    expect(site).toContain('No jobs match');
    expect(site).toContain('openRoleCount');
    // Lighter hydrate: Composer / SideMenu are dynamic chunks.
    expect(site).toMatch(/dynamic\(\(\)\s*=>\s*import\('\.\/Composer'\)/);
    expect(site).toMatch(/dynamic\(\(\)\s*=>\s*import\('\.\/SideMenu'\)/);
    const hook = fs.readFileSync(path.join(root, 'lib/site/useDiscoveryList.ts'), 'utf8');
    expect(hook).toContain('readInitialJobsFromDom');
    expect(hook).toContain('scheduleIdle');
    expect(hook).not.toContain("'requestIdleCallback' in window");
    const idle = fs.readFileSync(path.join(root, 'lib/site/scheduleIdle.ts'), 'utf8');
    expect(idle).toContain("typeof window.requestIdleCallback === 'function'");
    expect(idle).not.toContain("'requestIdleCallback' in window");
    expect(idle).toContain('window.setTimeout');
    // SSR: ready only when seed jobs exist — not hasInitialJobs alone (would empty-state).
    expect(hook).toMatch(
      /useState<'ready' \| 'loading' \| 'failed'>\(\(\) =>\s*seed\?\.jobs\.length \? 'ready' : 'loading'/,
    );
    expect(hook).not.toMatch(/seed\?\.jobs\.length \|\| hasInitialJobs \? 'ready'/);
    // Closing panel: day histogram (facets.day) + per-day job fetch — not one page of all soon jobs.
    expect(hook).toContain('soonDayGroupsFromFacets');
    expect(hook).toContain('closingDayGroups');
    expect(hook).toContain("deadlines: ['soon']");
    expect(hook).toContain('toClosingFilters');
    expect(hook).toContain('orgCatalogCount');
    expect(site).toContain('closingDayGroups');
    expect(site).toContain('setClosingSelectedDay');
  });

  it('site.css does not hide job chrome while boot is pending', () => {
    const css = fs.readFileSync(path.join(root, 'components/site/site.css'), 'utf8');
    expect(css).not.toMatch(
      /\.aj-root\[data-boot=['']pending['']\]\s+\.aj-zoom[\s\S]*visibility:\s*hidden/,
    );
    expect(css).not.toContain('data-seo-parked');
    expect(css).not.toMatch(
      /\.aj-root\[data-menu=['']collapsed['']\]:not\(\[data-ready\]\)\s+\.aj-menu\s*>\s*\*[\s\S]*visibility:\s*hidden/,
    );
    expect(css).not.toMatch(/\.aj-root\[data-menu=['']collapsed['']\]:not\(\[data-ready\]\)\s+\.aj-menu/);
  });
});
