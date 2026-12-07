/** UX-32: composer multi-chip wiring + nested @ picker (stay on `/`, no navigate). */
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

  it('uses a concise how-to placeholder', () => {
    expect(composer).toContain('Search or type @ for org, country…');
  });

  it('drills @ kinds with a chevron and back/forward nav, without kind-row icons', () => {
    expect(composer).toContain('aj-composer-nav');
    expect(composer).toContain('aria-label="Back"');
    expect(composer).toContain('aria-label="Forward"');
    expect(composer).toContain('aj-composer-kind');
    expect(composer).toContain('enterKind');
    expect(composer).toContain('goBack');
    expect(composer).toContain('goForward');
    // Kind rows are label + count + ChevronRight only (no Building2/MapPin style leads).
    expect(composer).not.toMatch(/KIND_ICON|Building2|MapPin|BriefcaseBusiness/);
  });

  it('stacks removable chips, stays on home, and never navigates from picks', () => {
    expect(composer).toContain('aj-composer-chips');
    expect(composer).toContain('onRemoveToken');
    expect(composer).toContain('onClear');
    expect(composer).not.toMatch(/from 'next\/link'|from \"next\/link\"/);
    expect(site).toContain('composerTokens');
    expect(site).toContain('addToken');
    expect(site).toContain('jobMatchesTokens');
    expect(site).not.toContain('location.assign');
    expect(suggest).toContain("'contract'");
    expect(suggest).toContain('action: \'token\'');
    expect(suggest).not.toMatch(/action:\s*'navigate'/);
  });

  it('keeps org_type on the public job whitelist for hub counts', () => {
    const load = fs.readFileSync(path.join(root, 'lib/site/loadJobs.ts'), 'utf8');
    expect(load).toContain('org_type: text(item.org_type)');
  });
});
