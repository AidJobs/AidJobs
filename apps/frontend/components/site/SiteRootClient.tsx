'use client';

import {
  BOOT_FAIL_OPEN_MS,
  CONTRAST_KEY,
  MOTION_KEY,
  TEXT_SIZE_KEY,
  readBootPrefsFromWindow,
  type SiteBootPrefs,
  type TextSize,
  type Theme,
} from '@/lib/site/siteBootPrefs';
import {
  createContext,
  useContext,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { THEME_KEY } from './siteSettingsKeys';

export type { TextSize };

export type BootPhase = 'pending' | 'ready' | 'failed';

type SiteSettings = {
  theme: Theme;
  textSize: TextSize;
  highContrast: boolean;
  reduceMotion: boolean;
  setTheme: (t: Theme) => void;
  setTextSize: (s: TextSize) => void;
  setHighContrast: (v: boolean) => void;
  setReduceMotion: (v: boolean) => void;
};

type SiteBootContextValue = {
  bootPhase: BootPhase;
  bootPrefs: Pick<SiteBootPrefs, 'menuCollapsed' | 'split'> | null;
};

const SiteContext = createContext<SiteSettings | null>(null);
const SiteBootContext = createContext<SiteBootContextValue>({ bootPhase: 'pending', bootPrefs: null });

export function useSiteSettings(): SiteSettings {
  const ctx = useContext(SiteContext);
  if (!ctx) throw new Error('useSiteSettings outside SiteRoot');
  return ctx;
}

export function useSiteBoot(): SiteBootContextValue {
  return useContext(SiteBootContext);
}

/** State kept in this browser's storage; hydrates from boot prefs / localStorage on first client render. */
export function usePersistentState<T>(key: string, initial: T): [T, (v: T) => void] {
  const [value, setValue] = useState<T>(() => {
    if (typeof window === 'undefined') return initial;
    try {
      const raw = localStorage.getItem(key);
      if (raw !== null) return JSON.parse(raw) as T;
    } catch {
      /* storage unavailable */
    }
    return initial;
  });
  const update = (v: T) => {
    setValue(v);
    try {
      localStorage.setItem(key, JSON.stringify(v));
    } catch {
      /* storage unavailable */
    }
  };
  return [value, update];
}

export function bootInitialPersistent<T>(key: string, pick: (p: SiteBootPrefs) => T, fallback: T): T {
  if (typeof window === 'undefined') return fallback;
  const boot = readBootPrefsFromWindow();
  try {
    const raw = localStorage.getItem(key);
    if (raw !== null) return JSON.parse(raw) as T;
  } catch {
    /* storage unavailable */
  }
  return pick(boot);
}

export default function SiteRootClient({
  fontClasses,
  settingsScript,
  children,
}: {
  fontClasses: string;
  settingsScript: ReactNode;
  children: ReactNode;
}) {
  const rootRef = useRef<HTMLDivElement>(null);
  const [bootPhase, setBootPhase] = useState<BootPhase>('pending');
  const [bootPrefs, setBootPrefs] = useState<Pick<SiteBootPrefs, 'menuCollapsed' | 'split'> | null>(null);

  const [theme, setThemeState] = useState<Theme>('light');
  const [textSize, setTextSizeState] = useState<TextSize>('m');
  const [highContrast, setHighContrastState] = useState(false);
  const [reduceMotion, setReduceMotionState] = useState(false);

  const setTheme = (t: Theme) => {
    setThemeState(t);
    try {
      localStorage.setItem(THEME_KEY, JSON.stringify(t));
    } catch {
      /* storage unavailable */
    }
  };
  const setTextSize = (s: TextSize) => {
    setTextSizeState(s);
    try {
      localStorage.setItem(TEXT_SIZE_KEY, JSON.stringify(s));
    } catch {
      /* storage unavailable */
    }
  };
  const setHighContrast = (v: boolean) => {
    setHighContrastState(v);
    try {
      localStorage.setItem(CONTRAST_KEY, JSON.stringify(v));
    } catch {
      /* storage unavailable */
    }
  };
  const setReduceMotion = (v: boolean) => {
    setReduceMotionState(v);
    try {
      localStorage.setItem(MOTION_KEY, JSON.stringify(v));
    } catch {
      /* storage unavailable */
    }
  };

  const completeBoot = (phase: 'ready' | 'failed') => {
    setBootPhase(phase);
    const el = rootRef.current;
    if (el) el.setAttribute('data-boot', phase);
  };

  useLayoutEffect(() => {
    const prefs = readBootPrefsFromWindow();
    setThemeState(prefs.theme);
    setTextSizeState(prefs.textSize);
    setHighContrastState(prefs.highContrast);
    setReduceMotionState(prefs.reduceMotion);
    setBootPrefs({ menuCollapsed: prefs.menuCollapsed, split: prefs.split });

    const el = rootRef.current;
    if (el) {
      el.setAttribute('data-theme', prefs.theme);
      el.setAttribute('data-contrast', prefs.highContrast ? 'high' : 'normal');
      el.setAttribute('data-motion', prefs.reduceMotion ? 'reduce' : 'full');
      if (prefs.textSize === 'm') el.removeAttribute('data-text');
      else el.setAttribute('data-text', prefs.textSize);
      if (prefs.menuCollapsed) el.setAttribute('data-menu', 'collapsed');
      else el.removeAttribute('data-menu');
      el.style.setProperty('--split', `${prefs.split}%`);
    }
    completeBoot('ready');
  }, []);

  useEffect(() => {
    if (bootPhase !== 'pending') return;
    const timer = window.setTimeout(() => completeBoot('failed'), BOOT_FAIL_OPEN_MS);
    return () => window.clearTimeout(timer);
  }, [bootPhase]);

  useEffect(() => {
    try {
      if (localStorage.getItem(THEME_KEY) === null && window.matchMedia('(prefers-color-scheme: dark)').matches) {
        setTheme('dark');
      }
    } catch {
      /* storage unavailable */
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <SiteBootContext.Provider value={{ bootPhase, bootPrefs }}>
      <SiteContext.Provider
        value={{ theme, textSize, highContrast, reduceMotion, setTheme, setTextSize, setHighContrast, setReduceMotion }}
      >
        <div
          ref={rootRef}
          className={`aj-root ${fontClasses}`}
          data-theme={theme}
          data-contrast={highContrast ? 'high' : 'normal'}
          data-motion={reduceMotion ? 'reduce' : 'full'}
          data-text={textSize === 'm' ? undefined : textSize}
          data-boot={bootPhase}
          aria-busy={bootPhase === 'pending' ? true : undefined}
          suppressHydrationWarning
        >
          {settingsScript}
          <div className="aj-zoom">{children}</div>
        </div>
      </SiteContext.Provider>
    </SiteBootContext.Provider>
  );
}