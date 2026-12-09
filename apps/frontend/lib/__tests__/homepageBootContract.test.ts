/** @jest-environment node */

import fs from 'fs';
import path from 'path';
import { BOOT_FAIL_OPEN_MS } from '../site/siteBootPrefs';

const root = path.join(__dirname, '..', '..');

describe('homepage boot contract (Phase A)', () => {
  it('renders PublicSite before InitialJobsScript in page source', () => {
    const page = fs.readFileSync(path.join(root, 'app/(site)/page.tsx'), 'utf8');
    const siteAt = page.indexOf('<PublicSite');
    const scriptAt = page.indexOf('<InitialJobsScript');
    expect(siteAt).toBeGreaterThan(-1);
    expect(scriptAt).toBeGreaterThan(-1);
    expect(siteAt).toBeLessThan(scriptAt);
    expect(page).toContain('openCount');
    expect(page).toContain('seoJobList');
    expect(page).toContain('closingFallback');
  });

  it('soft-fails job load in development and build; production still throws for ISR', () => {
    const page = fs.readFileSync(path.join(root, 'app/(site)/page.tsx'), 'utf8');
    expect(page).toContain("NODE_ENV === 'development'");
    expect(page).toContain('softFail');
    expect(page).toMatch(/if\s*\(\s*!softFail\s*\)\s*throw\s+error/);
  });

  it('FOUC boot script is not passed through the client SiteRoot', () => {
    const chrome = fs.readFileSync(path.join(root, 'components/site/SiteChrome.tsx'), 'utf8');
    const client = fs.readFileSync(path.join(root, 'components/site/SiteRootClient.tsx'), 'utf8');
    expect(chrome).not.toContain('SiteSettingsScript');
    expect(chrome).not.toContain('settingsScript');
    expect(client).not.toContain('settingsScript');
    expect(client).toContain('id="aj-root"');
  });

  it('site.css hides .aj-zoom only while data-boot is pending; SEO island stays visible', () => {
    const css = fs.readFileSync(path.join(root, 'components/site/site.css'), 'utf8');
    expect(css).toMatch(/\.aj-root\[data-boot=['']pending['']\]\s+\.aj-zoom[\s\S]*visibility:\s*hidden/);
    expect(css).toMatch(
      /\.aj-root\[data-boot=['']pending['']\]\s+#aidjobs-initial-jobs-seo[\s\S]*visibility:\s*visible/,
    );
    expect(css).toMatch(/animation:\s*aj-boot-failopen\s+0s\s+linear\s+4s\s+forwards/);
    expect(css).toContain('@keyframes aj-boot-failopen');
    expect(css).not.toContain('data-ready');
  });

  it('SiteRootClient orchestrates data-boot and fail-open', () => {
    const client = fs.readFileSync(path.join(root, 'components/site/SiteRootClient.tsx'), 'utf8');
    expect(client).toContain('data-boot');
    expect(client).toContain('useLayoutEffect');
    expect(client).toContain('BOOT_FAIL_OPEN_MS');
    expect(BOOT_FAIL_OPEN_MS).toBe(4000);
    expect(client).toContain('aria-busy');
    expect(client).toContain('useSiteBoot');
    expect(client).not.toContain('data-ready');
  });

  it('PublicSite soft-revalidate waits for boot', () => {
    const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');
    expect(site).toContain("bootPhase === 'pending'");
    expect(site).toContain('bootInitialPersistent');
  });

  it('homepage ISR uses discovery page seed, not full loadOpenJobs', () => {
    const page = fs.readFileSync(path.join(root, 'app/(site)/page.tsx'), 'utf8');
    expect(page).toContain('searchDiscoveryPage');
    expect(page).toContain('DISCOVERY_PAGE_SIZE');
    expect(page).not.toContain('loadOpenJobs');
    const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');
    expect(site).toContain('useDiscoveryList');
    expect(site).not.toContain('loadOpenJobs');
  });
});