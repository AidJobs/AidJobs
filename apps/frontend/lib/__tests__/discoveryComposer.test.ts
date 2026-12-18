/** UX-32: Cursor-style compose→Enter composer (inline mentions, no chips-above, no navigate). */
import fs from 'fs';
import path from 'path';

const root = path.join(__dirname, '../..');
const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');
const composer = fs.readFileSync(path.join(root, 'components/site/Composer.tsx'), 'utf8');
const css = fs.readFileSync(path.join(root, 'components/site/site.css'), 'utf8');
const suggest = fs.readFileSync(path.join(root, 'lib/site/composerSuggest.ts'), 'utf8');
const draft = fs.readFileSync(path.join(root, 'lib/site/composerDraft.ts'), 'utf8');

describe('UX-32 discovery composer (Cursor model)', () => {
  it('wires Composer in both slots', () => {
    // LCP island: Composer is a dynamic chunk (still used in both search slots).
    expect(site).toMatch(/dynamic\(\(\)\s*=>\s*import\('\.\/Composer'\)/);
    expect(site).toContain("searchBox('down')");
    expect(site).toContain("searchBox('up')");
  });

  it('keeps draft vs committed and does not mirror into pills', () => {
    expect(site).toContain('composerDraft');
    expect(site).toContain('composerCommitted');
    expect(site).toContain('commitPromotedSnapshot');
    expect(site).not.toContain('mirrorTokenOn');
    expect(site).not.toContain('location.assign');
    expect(site).toContain('committedMentions');
  });

  it('does not remount the SEO catalogue when a ready filter yields zero matches', () => {
    // After first interactive ready, SEO island stays off (showSeoIsland); empty state is interactive only.
    expect(site).toContain("load === 'ready'");
    expect(site).toContain('showSeoIsland');
    expect(site).toContain('seoJobList');
    expect(site).toContain('No jobs match');
    expect(site).not.toContain('seedingInitialJobs');
  });

  it('uses inline accent @mentions (not chip boxes), submit icon, and compose→Enter', () => {
    expect(composer).toContain('aj-composer-mention');
    expect(composer).toContain('@{seg.mention.label}');
    expect(composer).toContain('aj-composer-submit-btn');
    expect(composer).toContain('title="Search"');
    expect(composer).toContain('ArrowRight');
    expect(composer).toContain('commitNow');
    expect(composer).toContain('DEMO_SCRIPTS');
    expect(composer).toContain('setDemoPaused(false)');
    expect(composer).not.toContain('aj-composer-chips');
    expect(composer).not.toContain('aj-composer-mention-x');
    expect(composer).not.toContain('aj-composer-search-btn');
    expect(composer).toContain('className="aj-composer-mention"');
    expect(composer).not.toMatch(/import \{[^}]*\bSearch\b[^}]*\} from 'lucide-react'/);
    expect(composer).not.toMatch(/from 'next\/link'|from \"next\/link\"/);
    expect(css).toContain('pointer-events: none');
    expect(css).toMatch(/\.aj-composer-mention[\s\S]*?color:\s*var\(--text\)/);
    expect(css).toContain('scrollbar-width: none');
    expect(css).toContain('align-items: baseline');
    expect(css).toMatch(/\.aj-composer-actions[\s\S]*?top:\s*50%/);
  });

  it('lets @ drill own Enter insert; free-text suggestions do not steal Enter', () => {
    expect(composer).toContain('showAtKinds || showAtItems');
    expect(composer).toContain('commitNow()');
  });

  it('has a pure draft module and no LLM path', () => {
    expect(draft).toContain('commitSnapshot');
    expect(draft).toContain('DEMO_SCRIPTS');
    expect(suggest).not.toMatch(/openrouter|trinity|openai|anthropic/i);
  });

  it('keeps org_type and ein_verified on the public job whitelist for hub counts', () => {
    const mapper = fs.readFileSync(path.join(root, 'lib/site/toRawJob.ts'), 'utf8');
    expect(mapper).toContain('org_type: text(item.org_type)');
    expect(mapper).toContain('ein_verified: item.ein_verified === true');
    const load = fs.readFileSync(path.join(root, 'lib/site/loadJobs.ts'), 'utf8');
    const discovery = fs.readFileSync(path.join(root, 'lib/site/discoverySearch.ts'), 'utf8');
    expect(load).toContain("from './toRawJob'");
    expect(discovery).toContain("from './toRawJob'");
  });
});
