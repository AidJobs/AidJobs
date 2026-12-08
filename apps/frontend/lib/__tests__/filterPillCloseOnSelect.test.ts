/** @jest-environment node */

import fs from 'fs';
import path from 'path';

const root = path.join(__dirname, '..', '..');
const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');

describe('desktop filter pills close on select', () => {
  it('defines pickFromPill that dismisses the popover on desktop only', () => {
    expect(site).toContain('const pickFromPill');
    expect(site).toContain('if (!phone) setPopover(null)');
    expect(site).toContain('const phone = useIsPhone()');
  });

  it('routes every main-panel OptionList pick through pickFromPill', () => {
    const pillsStart = site.indexOf('const pills = (');
    // Pills block ends before the searchBox / Composer wiring (catalog comes from discovery now).
    const pillsEnd = site.indexOf('const onComposerCommit');
    expect(pillsStart).toBeGreaterThan(-1);
    expect(pillsEnd).toBeGreaterThan(pillsStart);
    const pills = site.slice(pillsStart, pillsEnd);
    const onPicks = [...pills.matchAll(/onPick=\{([^}]+)\}/g)].map((m) => m[1].trim());
    expect(onPicks.length).toBeGreaterThanOrEqual(4);
    for (const expr of onPicks) {
      expect(expr.startsWith('pickFromPill(')).toBe(true);
    }
    expect(pills).toContain('pickFromPill(toggler(setCountries))(GLOBAL_ROSTER)');
    expect(pills).toContain("pickFromPill((k) => togglePick('work', k))('Remote')");
  });
});
