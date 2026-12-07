import { LANGUAGE_MARKS, MENU_DIGRAPHS } from '../site/menuDigraphs';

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

  it('maps advert languages to short marks', () => {
    expect(LANGUAGE_MARKS).toEqual({
      English: 'En',
      French: 'Fr',
      Spanish: 'Es',
      Portuguese: 'Pt',
      Arabic: 'Ar',
      Swahili: 'Sw',
      Amharic: 'Am',
      German: 'De',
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

  it('uses distinct Level icons and language marks on option rows', () => {
    const fs = require('fs') as typeof import('fs');
    const path = require('path') as typeof import('path');
    const site = fs.readFileSync(path.join(__dirname, '../../components/site/PublicSite.tsx'), 'utf8');
    expect(site).toContain('Entry: <Sprout');
    expect(site).toContain("'Mid-career': <TrendingUp");
    expect(site).toContain('Senior: <Mountain');
    expect(site).toContain('Leadership: <Crown');
    expect(site).toContain("'Support staff': <HandHelping");
    expect(site).toContain('LEVEL_ICONS[v]');
    expect(site).toContain('LANGUAGE_MARKS[v]');
    expect(site).toContain('<LanguageMark letters={LANGUAGE_MARKS[v]}');
    expect(site).not.toMatch(
      /facetSection\(\s*'level'[\s\S]*?\(\) => <Layers size=\{15\} strokeWidth=\{1\.8\} \/>,/,
    );
    expect(site).not.toMatch(
      /facetSection\(\s*'language'[\s\S]*?\(\) => <Languages size=\{15\} strokeWidth=\{1\.8\} \/>,/,
    );
  });
});
