import { THEME_KEY } from '@/components/site/siteSettingsKeys';

/** localStorage keys — must match SiteSettingsScript / usePersistentState. */
export const TEXT_SIZE_KEY = 'aidjobs.textSize';
export const CONTRAST_KEY = 'aidjobs.contrast';
export const MOTION_KEY = 'aidjobs.motion';
export const MENU_COLLAPSED_KEY = 'aidjobs.menuCollapsed';
export const SPLIT_KEY = 'aidjobs.split';

export type Theme = 'light' | 'dark';
export type TextSize = 'm' | 'l' | 'xl';

export type SiteBootPrefs = {
  theme: Theme;
  textSize: TextSize;
  highContrast: boolean;
  reduceMotion: boolean;
  menuCollapsed: boolean;
  split: number;
};

export const SPLIT_DEFAULT = 56;
export const SPLIT_MIN = 42;
export const SPLIT_MAX = 68;

export const DEFAULT_BOOT_PREFS: SiteBootPrefs = {
  theme: 'light',
  textSize: 'm',
  highContrast: false,
  reduceMotion: false,
  menuCollapsed: false,
  split: SPLIT_DEFAULT,
};

/** Max wait before fail-open unmasks `.aj-zoom` (see SiteRootClient). */
export const BOOT_FAIL_OPEN_MS = 4000;

export const BOOT_PREFS_GLOBAL = '__AIDJOBS_BOOT_PREFS__';

declare global {
  interface Window {
    __AIDJOBS_BOOT_PREFS__?: SiteBootPrefs;
  }
}

function readJson<T>(key: string): T | null {
  try {
    const raw = localStorage.getItem(key);
    if (raw === null) return null;
    return JSON.parse(raw) as T;
  } catch {
    return null;
  }
}

function resolveTheme(): Theme {
  const stored = readJson<unknown>(THEME_KEY);
  if (stored === 'light' || stored === 'dark') return stored;
  try {
    if (window.matchMedia('(prefers-color-scheme: dark)').matches) return 'dark';
  } catch {
    /* matchMedia unavailable */
  }
  return 'light';
}

function resolveTextSize(): TextSize {
  const stored = readJson<unknown>(TEXT_SIZE_KEY);
  if (stored === 'l' || stored === 'xl') return stored;
  return 'm';
}

function resolveSplit(): number {
  const stored = readJson<unknown>(SPLIT_KEY);
  if (typeof stored === 'number' && stored >= SPLIT_MIN && stored <= SPLIT_MAX) return stored;
  return SPLIT_DEFAULT;
}

/** Reads stored prefs from localStorage; safe on server (returns defaults). */
export function readStoredSitePrefs(): SiteBootPrefs {
  if (typeof window === 'undefined') return DEFAULT_BOOT_PREFS;
  return {
    theme: resolveTheme(),
    textSize: resolveTextSize(),
    highContrast: readJson<boolean>(CONTRAST_KEY) === true,
    reduceMotion: readJson<boolean>(MOTION_KEY) === true,
    menuCollapsed: readJson<boolean>(MENU_COLLAPSED_KEY) === true,
    split: resolveSplit(),
  };
}

/** First client paint: FOUC script may have set `window.__AIDJOBS_BOOT_PREFS__` already. */
export function readBootPrefsFromWindow(): SiteBootPrefs {
  if (typeof window === 'undefined') return DEFAULT_BOOT_PREFS;
  return window.__AIDJOBS_BOOT_PREFS__ ?? readStoredSitePrefs();
}