import { describe, it, expect, beforeEach, afterEach, jest } from '@jest/globals';
import type { CommitSnapshot } from '../site/composerDraft';
import {
  isNonEmptyCommit,
  parseRecent,
  pushRecent,
  readRecent,
  recentFromCommit,
  recentIdentityKey,
  recentSearchLabel,
  removeRecent,
  RECENT_KEY,
  RECENT_MAX,
  recordRecentJob,
  recordRecentLanding,
  recordRecentSearch,
  writeRecent,
  type RecentItem,
} from '../site/recentHistory';

const store: Record<string, string> = {};

const mockLocalStorage = {
  getItem: (key: string) => store[key] ?? null,
  setItem: (key: string, value: string) => {
    store[key] = value;
  },
  removeItem: (key: string) => {
    delete store[key];
  },
  clear: () => {
    for (const key of Object.keys(store)) delete store[key];
  },
};

Object.defineProperty(global, 'localStorage', {
  value: mockLocalStorage,
  writable: true,
});

describe('recentHistory', () => {
  beforeEach(() => {
    mockLocalStorage.clear();
  });

  afterEach(() => {
    mockLocalStorage.clear();
  });

  it('parses valid rows and drops junk', () => {
    expect(
      parseRecent([
        { type: 'landing', kind: 'org', path: '/org/wateraid', label: 'WaterAid', at: 1 },
        { type: 'job', id: 'j1', title: 'Officer', org: 'Plan', href: '/jobs/officer-j1', at: 2 },
        { type: 'search', text: 'MEAL', mentions: [{ kind: 'country', key: 'NG', label: 'Nigeria' }], at: 3 },
        { type: 'nope' },
        null,
      ]),
    ).toEqual([
      { type: 'landing', kind: 'org', path: '/org/wateraid', label: 'WaterAid', at: 1 },
      { type: 'job', id: 'j1', title: 'Officer', org: 'Plan', href: '/jobs/officer-j1', at: 2 },
      {
        type: 'search',
        text: 'MEAL',
        mentions: [{ kind: 'country', key: 'NG', label: 'Nigeria' }],
        at: 3,
      },
    ]);
  });

  it('bumps identical activity to the top and caps at 10', () => {
    const base: RecentItem[] = [];
    let list = base;
    for (let i = 0; i < 12; i++) {
      list = pushRecent(list, {
        type: 'landing',
        kind: 'country',
        path: `/country/c${i}`,
        label: `C${i}`,
        at: i,
      });
    }
    expect(list).toHaveLength(RECENT_MAX);
    expect(list[0].type === 'landing' && list[0].path).toBe('/country/c11');

    list = pushRecent(list, {
      type: 'landing',
      kind: 'country',
      path: '/country/c5',
      label: 'C5',
      at: 99,
    });
    expect(list[0]).toMatchObject({ path: '/country/c5', at: 99 });
    expect(list.filter((r) => r.type === 'landing' && r.path === '/country/c5')).toHaveLength(1);
  });

  it('dedupes committed searches by snapshot, not by result count', () => {
    const a = recentFromCommit({
      text: 'climate',
      mentions: [{ id: 'm1', kind: 'org', key: 'WaterAid', label: 'WaterAid' }],
    } satisfies CommitSnapshot, 1)!;
    const b = recentFromCommit({
      text: 'climate',
      mentions: [{ id: 'm9', kind: 'org', key: 'WaterAid', label: 'WaterAid' }],
    } satisfies CommitSnapshot, 2)!;
    expect(recentIdentityKey(a)).toBe(recentIdentityKey(b));
    const list = pushRecent(pushRecent([], a), b);
    expect(list).toHaveLength(1);
    expect(list[0].at).toBe(2);
    expect(JSON.stringify(list[0])).not.toMatch(/count|results/i);
  });

  it('skips empty composer commits', () => {
    expect(isNonEmptyCommit({ text: '', mentions: [] })).toBe(false);
    expect(recentFromCommit({ text: '', mentions: [] })).toBeNull();
    expect(isNonEmptyCommit({ text: 'x', mentions: [] })).toBe(true);
  });

  it('formats search labels without inventing counts', () => {
    expect(
      recentSearchLabel({
        type: 'search',
        text: 'WASH',
        mentions: [{ kind: 'org', key: 'WaterAid', label: 'WaterAid' }],
        at: 1,
      }),
    ).toBe('WaterAid · WASH');
  });

  it('reads and writes the aidjobs.recent key', () => {
    recordRecentLanding({ kind: 'hub', path: '/hubs/un', label: 'UN' });
    recordRecentJob({
      id: 'abc',
      title: 'Advisor',
      org: 'UNICEF',
      href: '/jobs/advisor-abc',
    });
    recordRecentSearch({ text: 'remote', mentions: [] });
    const list = readRecent();
    expect(list).toHaveLength(3);
    expect(list[0].type).toBe('search');
    expect(localStorage.getItem(RECENT_KEY)).toContain('"type":"search"');
    writeRecent([]);
    expect(readRecent()).toEqual([]);
  });

  it('removes one Recent row without clearing the rest', () => {
    const a: RecentItem = {
      type: 'search',
      text: 'climate',
      mentions: [],
      at: 1,
    };
    const b: RecentItem = {
      type: 'job',
      id: 'j1',
      title: 'Officer',
      org: 'Plan',
      href: '/jobs/officer-j1',
      at: 2,
    };
    const list = pushRecent(pushRecent([], a), b);
    expect(removeRecent(list, a)).toEqual([b]);
    expect(removeRecent(list, a)).toHaveLength(1);
  });
});

describe('UX-32 Recent menu placement (source)', () => {
  it('shows Recent only when desktop expanded; not collapsed rail or phone drawer', () => {
    const fs = jest.requireActual('fs') as typeof import('fs');
    const path = jest.requireActual('path') as typeof import('path');
    const root = path.join(__dirname, '../..');
    const menu = fs.readFileSync(path.join(root, 'components/site/SideMenu.tsx'), 'utf8');
    const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');
    expect(menu).toContain('data-testid="aj-recent"');
    expect(menu).toContain('showRecent');
    expect(menu).toContain('showRecent: true');
    expect(menu).toContain('showRecent: false');
    expect(menu).toContain('RECENT_EMPTY_COPY');
    expect(site).toContain('onRecentSelect');
    expect(site).toContain('recentFromCommit');
  });

  it('places Recent below facets, defaults sections closed, and wires per-row More menu', () => {
    const fs = jest.requireActual('fs') as typeof import('fs');
    const path = jest.requireActual('path') as typeof import('path');
    const root = path.join(__dirname, '../..');
    const menu = fs.readFileSync(path.join(root, 'components/site/SideMenu.tsx'), 'utf8');
    const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');
    const css = fs.readFileSync(path.join(root, 'components/site/site.css'), 'utf8');
    const bodyStart = menu.indexOf('function MenuBody');
    const sectionsIdx = menu.indexOf('props.sections.map', bodyStart);
    const recentRenderIdx = menu.indexOf('{showRecent &&', bodyStart);
    expect(bodyStart).toBeGreaterThan(-1);
    expect(sectionsIdx).toBeGreaterThan(bodyStart);
    expect(recentRenderIdx).toBeGreaterThan(sectionsIdx);
    expect(menu).toContain('?? s.defaultOpen ?? false');
    expect(menu).toContain('onContextMenu');
    expect(menu).toContain('data-testid="aj-recent-more"');
    expect(menu).toContain('label="More"');
    expect(menu).toContain('MoreVertical');
    expect(menu).toContain('History');
    expect(menu).toMatch(/>\s*Remove\s*</);
    expect(menu).not.toContain('Remove from Recent');
    expect(menu).toContain('Remove from Saved');
    expect(menu).toContain("document.querySelector('.aj-root')");
    expect(site).toContain('onRecentRemove');
    expect(site).toContain('onRecentToggleSave');
    expect(site).toContain('Always the home detail panel');
    expect(css).toContain('.aj-recent-menu');
    expect(css).toContain('.aj-recent-more');
    expect(css).toContain('.aj-recent-row');
  });

  it('records landing, job leaf, and composer commit paths', () => {
    const fs = jest.requireActual('fs') as typeof import('fs');
    const path = jest.requireActual('path') as typeof import('path');
    const root = path.join(__dirname, '../..');
    const landing = fs.readFileSync(path.join(root, 'components/site/LandingPageView.tsx'), 'utf8');
    const job = fs.readFileSync(path.join(root, 'components/site/JobPageView.tsx'), 'utf8');
    const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');
    const recorder = fs.readFileSync(path.join(root, 'components/site/RecordRecent.tsx'), 'utf8');
    expect(landing).toContain('RecordRecentLanding');
    expect(job).toContain('RecordRecentJob');
    expect(recorder).toContain('isDocumentReload');
    expect(site).toContain("type: 'job'");
    expect(site).toContain('recentFromCommit');
  });
});
