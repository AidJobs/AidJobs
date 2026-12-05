/** UX-32: slim menu — catalogues out; desktop keeps title-fact facets in the rail. */
import fs from 'fs';
import path from 'path';

const root = path.join(__dirname, '../..');
const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');

describe('UX-32 slim menu', () => {
  it('does not put catalogue browse sections in the side menu', () => {
    expect(site).not.toContain('browseSections');
    expect(site).not.toMatch(/title: 'Organisations'/);
    expect(site).not.toMatch(/title: 'Countries'/);
    expect(site).not.toMatch(/title: 'Hubs'/);
    expect(site).not.toMatch(/title: 'Functions'/);
    expect(site).not.toMatch(/title: 'Roles'/);
  });

  it('puts title-fact facets on the desktop rail, not the phone drawer', () => {
    expect(site).toContain('sections={facetSections}');
    expect(site).toContain('drawerSections={[]}');
    expect(site).toMatch(/facetSections\.map\(\(s\) =>/);
  });

  it('keeps the Filters pill phone-only (desktop uses the rail)', () => {
    // Include the wrapping span (lg:hidden sits outside the aria-label).
    const from = site.lastIndexOf('<span', site.indexOf('aria-label={pickCount ? `Filters'));
    const filtersBtn = site.slice(from, site.indexOf('label="Sector"'));
    expect(filtersBtn).toContain('Filters');
    expect(filtersBtn).toContain('lg:hidden');
  });
});
