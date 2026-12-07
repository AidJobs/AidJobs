/** @jest-environment node */

import fs from 'fs';
import path from 'path';
import {
  BOOT_FAIL_OPEN_MS,
  BOOT_PREFS_GLOBAL,
  CONTRAST_KEY,
  MENU_COLLAPSED_KEY,
  MOTION_KEY,
  SPLIT_KEY,
  TEXT_SIZE_KEY,
  DEFAULT_BOOT_PREFS,
} from '../site/siteBootPrefs';
import { THEME_KEY } from '@/components/site/siteSettingsKeys';

const root = path.join(__dirname, '..', '..');

describe('siteBootPrefs', () => {
  it('exports storage keys aligned with SiteSettingsScript and usePersistentState', () => {
    const script = fs.readFileSync(path.join(root, 'components/site/SiteSettingsScript.tsx'), 'utf8');
    expect(script).toContain('THEME_KEY');
    expect(script).toContain('TEXT_SIZE_KEY');
    expect(script).toContain('CONTRAST_KEY');
    expect(script).toContain('MOTION_KEY');
    expect(script).toContain('MENU_COLLAPSED_KEY');
    expect(script).toContain('SPLIT_KEY');
    expect(script).toContain('BOOT_PREFS_GLOBAL');
    expect(script).toContain("data-boot','pending'");
    expect(script).toContain("getElementById('aj-root')");
    expect(THEME_KEY).toBe('aidjobs.theme');
  });

  it('FOUC exposes boot prefs on window and is emitted from root layout head', () => {
    const script = fs.readFileSync(path.join(root, 'components/site/SiteSettingsScript.tsx'), 'utf8');
    const layout = fs.readFileSync(path.join(root, 'app/layout.tsx'), 'utf8');
    expect(script).toContain(`window.\${BOOT_PREFS_GLOBAL}=`);
    expect(script).toContain('buildSiteSettingsBootScript');
    expect(layout).toContain('buildSiteSettingsBootScript');
    expect(layout).toContain('<head>');
    expect(layout).not.toContain('settingsScript');
  });

  it('defines sane defaults', () => {
    expect(DEFAULT_BOOT_PREFS.split).toBe(56);
    expect(DEFAULT_BOOT_PREFS.menuCollapsed).toBe(false);
    expect(BOOT_FAIL_OPEN_MS).toBe(4000);
  });
});