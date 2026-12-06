import { MENU_DIGRAPHS } from '../site/menuDigraphs';

describe('menu digraphs', () => {
  it('locks AJ for All open jobs and the facet map', () => {
    expect(MENU_DIGRAPHS).toEqual({
      allOpenJobs: 'AJ',
      saved: 'SV',
      contract: 'CT',
      level: 'LV',
      openTo: 'OT',
      workStyle: 'WS',
      advertLanguage: 'LG',
    });
  });

  it('wires digraphs into the collapsed rail path', () => {
    const fs = require('fs') as typeof import('fs');
    const path = require('path') as typeof import('path');
    const root = path.join(__dirname, '../..');
    const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');
    const menu = fs.readFileSync(path.join(root, 'components/site/SideMenu.tsx'), 'utf8');
    expect(site).toContain("digraph: MENU_DIGRAPHS.allOpenJobs");
    expect(site).toContain('digraph: MENU_DIGRAPHS.saved');
    expect(site).toContain('MENU_DIGRAPHS.contract');
    expect(site).toContain('MENU_DIGRAPHS.level');
    expect(site).toContain('MENU_DIGRAPHS.openTo');
    expect(site).toContain('MENU_DIGRAPHS.workStyle');
    expect(site).toContain('MENU_DIGRAPHS.advertLanguage');
    expect(menu).toContain('collapsed && entry.digraph');
    expect(menu).toContain('section.digraph');
    expect(menu).toContain('aj-digraph');
  });
});
