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
  });

  it('PublicSite reads the seed from the DOM', () => {
    const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');
    expect(site).toContain('readInitialJobsFromDom');
    expect(site).not.toMatch(/initialJobs:/);
    expect(site).toContain('seoJobList');
  });
});