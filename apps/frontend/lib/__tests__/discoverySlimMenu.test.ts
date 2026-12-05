/** UX-32 PR 1: slim side menu — catalogues and title-fact facets leave the rail. */
import fs from 'fs';
import path from 'path';

const root = path.join(__dirname, '../..');
const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');

describe('UX-32 slim menu (PR 1)', () => {
  it('does not pass browse or facet sections into SideMenu', () => {
    expect(site).not.toMatch(/sections=\{\[\.\.\.browseSections/);
    expect(site).not.toMatch(/sections=\{\[\.\.\.facetSections/);
    expect(site).not.toContain('...browseSections');
    // Phone drawer must not reintroduce catalogues.
    expect(site).not.toMatch(/drawerSections=\{\[[\s\S]*browseSections/);
  });

  it('keeps title-fact facets for the Filters sheet and shows Filters on every breakpoint', () => {
    expect(site).toContain('const facetSections');
    expect(site).toMatch(/facetSections\.map\(\(s\) =>/);
    // Filters pill was phone-only (lg:hidden); desktop must open the same sheet.
    const filtersBtn = site.slice(site.indexOf('aria-label={pickCount ? `Filters'), site.indexOf('label="Sector"'));
    expect(filtersBtn).toContain('Filters');
    expect(filtersBtn).not.toContain('lg:hidden');
  });

  it('defaults the desktop menu to the collapsed icon rail', () => {
    expect(site).toMatch(/usePersistentState<boolean>\('aidjobs\.menuCollapsed',\s*true\)/);
  });
});
