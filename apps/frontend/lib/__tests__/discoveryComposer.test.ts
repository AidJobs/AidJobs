/** UX-32 PR 2: composer wired into PublicSite (grow, starters, @ pickers; lint-safe flat list). */
import fs from 'fs';
import path from 'path';

const root = path.join(__dirname, '../..');
const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');
const composer = fs.readFileSync(path.join(root, 'components/site/Composer.tsx'), 'utf8');
const suggest = fs.readFileSync(path.join(root, 'lib/site/composerSuggest.ts'), 'utf8');

describe('UX-32 discovery composer', () => {
  it('replaces the plain search input with Composer in both slots', () => {
    expect(site).toContain("import Composer from './Composer'");
    expect(site).toContain("searchBox('down')");
    expect(site).toContain("searchBox('up')");
    expect(site).not.toMatch(/placeholder="Search roles, organisations, places"/);
  });

  it('grows while typing and supports @ pickers without an LLM path', () => {
    expect(composer).toContain("grow: 'up' | 'down'");
    expect(composer).toContain('parseAtQuery');
    expect(composer).toContain('pickStarters');
    expect(composer).toContain('groupSuggestions');
    expect(suggest).not.toMatch(/openrouter|trinity|openai|anthropic/i);
  });

  it('keeps org_type on the public job whitelist for hub counts', () => {
    const load = fs.readFileSync(path.join(root, 'lib/site/loadJobs.ts'), 'utf8');
    expect(load).toContain('org_type: text(item.org_type)');
  });
});
