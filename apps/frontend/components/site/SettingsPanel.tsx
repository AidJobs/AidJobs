'use client';

import Link from 'next/link';
import { BookOpen, Info, Moon, PersonStanding, Shield, Sun } from 'lucide-react';
import { placeRailPanel } from './SideMenu';
import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import Tip from './Tip';
import { useSiteSettings, type TextSize } from './SiteRoot';

type Side = 'top' | 'right';

export function ThemeToggle({ side = 'top' }: { side?: Side }) {
  const { theme, setTheme } = useSiteSettings();
  const label = theme === 'light' ? 'Dark mode' : 'Light mode';
  return (
    <Tip label={label} side={side}>
      <button type="button" className="aj-icon-btn" onClick={() => setTheme(theme === 'light' ? 'dark' : 'light')} aria-label={label}>
        {theme === 'light' ? <Moon size={15} strokeWidth={1.7} /> : <Sun size={15} strokeWidth={1.7} />}
      </button>
    </Tip>
  );
}

const SIZES: Array<{ key: TextSize; label: string }> = [
  { key: 'm', label: 'A' },
  { key: 'l', label: 'A+' },
  { key: 'xl', label: 'A++' },
];

function AccessibilityBody({
  textSize,
  setTextSize,
  highContrast,
  setHighContrast,
  reduceMotion,
  setReduceMotion,
}: {
  textSize: TextSize;
  setTextSize: (v: TextSize) => void;
  highContrast: boolean;
  setHighContrast: (v: boolean) => void;
  reduceMotion: boolean;
  setReduceMotion: (v: boolean) => void;
}) {
  return (
    <>
      <div className="aj-title">Accessibility</div>
      <div className="flex flex-col gap-1.5">
        <span className="aj-muted">Text size</span>
        <div className="flex gap-1.5" role="radiogroup" aria-label="Text size">
          {SIZES.map((s) => (
            <button key={s.key} type="button" className="aj-pill" data-active={textSize === s.key} onClick={() => setTextSize(s.key)} role="radio" aria-checked={textSize === s.key}>
              {s.label}
            </button>
          ))}
        </div>
      </div>
      <label className="flex items-center justify-between gap-2">
        <span>Higher contrast</span>
        <input type="checkbox" checked={highContrast} onChange={(e) => setHighContrast(e.target.checked)} />
      </label>
      <label className="flex items-center justify-between gap-2">
        <span>Reduce motion</span>
        <input type="checkbox" checked={reduceMotion} onChange={(e) => setReduceMotion(e.target.checked)} />
      </label>
      <span className="aj-faint">Saved on this device.</span>
    </>
  );
}

type AboutPrivacyPos = { left: number; top: number; maxHeight: number };

const ABOUT_PRIVACY_ESTIMATE = Math.min(typeof window !== 'undefined' ? window.innerHeight * 0.7 : 400, 56 + 2 * 38);

/** About + Privacy — same footer strip as theme / accessibility (not a primary nav item). */
export function AboutPrivacyPanel({ side = 'top' }: { side?: Side }) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<AboutPrivacyPos | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const place = () => {
      const b = button.current?.getBoundingClientRect();
      if (!b) return;
      if (side === 'right') {
        setPos(placeRailPanel(b, ABOUT_PRIVACY_ESTIMATE));
        return;
      }
      const root = document.querySelector('.aj-root')?.getBoundingClientRect();
      const pad = 8;
      const width = 260;
      const leftBound = root?.left ?? 0;
      const topBound = root?.top ?? 0;
      const rightBound = root?.right ?? window.innerWidth;
      const bottomBound = root?.bottom ?? window.innerHeight;
      const maxHeight = Math.max(120, Math.min(ABOUT_PRIVACY_ESTIMATE, bottomBound - topBound - pad * 2));
      let left = Math.min(Math.max(b.left, leftBound + pad), rightBound - pad - width);
      let top = b.top - maxHeight - 8;
      if (top < topBound + pad) top = Math.min(b.bottom + 8, bottomBound - pad - maxHeight);
      setPos({ left, top, maxHeight });
    };
    place();
    const close = (e: MouseEvent) => {
      const t = e.target as Node;
      if (!panel.current?.contains(t) && !button.current?.contains(t) && !ref.current?.contains(t)) setOpen(false);
    };
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    window.addEventListener('resize', place);
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', escape);
    return () => {
      window.removeEventListener('resize', place);
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', escape);
    };
  }, [open, side]);

  const layer = typeof document !== 'undefined' ? document.querySelector('.aj-root') : null;

  return (
    <div ref={ref} className="relative">
      <Tip label="About and Privacy" side={side}>
        <button
          ref={button}
          type="button"
          className="aj-icon-btn"
          data-active={open}
          onClick={() => setOpen(!open)}
          aria-label="About and Privacy"
          aria-expanded={open}
          aria-haspopup="menu"
        >
          <Info size={15} strokeWidth={1.7} />
        </button>
      </Tip>
      {open &&
        layer &&
        pos &&
        createPortal(
          <div
            ref={panel}
            className="aj-popover aj-scroll fixed"
            style={{ left: pos.left, top: pos.top, width: 260, maxHeight: pos.maxHeight }}
            role="menu"
            aria-label="About and Privacy"
          >
            <div className="aj-section-label" style={{ padding: '6px 8px 6px' }}>
              About and Privacy
            </div>
            <div className="flex flex-col gap-0.5">
              <Link href="/about" className="aj-nav" role="menuitem" onClick={() => setOpen(false)}>
                <span className="flex h-4 w-4 shrink-0 items-center justify-center">
                  <BookOpen size={14} strokeWidth={1.8} />
                </span>
                <span className="min-w-0 truncate">About</span>
              </Link>
              <Link href="/privacy" className="aj-nav" role="menuitem" onClick={() => setOpen(false)}>
                <span className="flex h-4 w-4 shrink-0 items-center justify-center">
                  <Shield size={14} strokeWidth={1.8} />
                </span>
                <span className="min-w-0 truncate">Privacy</span>
              </Link>
            </div>
          </div>,
          layer,
        )}
    </div>
  );
}

export function AccessibilityPanel({ side = 'top' }: { side?: Side }) {
  const { textSize, setTextSize, highContrast, setHighContrast, reduceMotion, setReduceMotion } = useSiteSettings();
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ left: number; top: number } | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const body = (
    <AccessibilityBody
      textSize={textSize}
      setTextSize={setTextSize}
      highContrast={highContrast}
      setHighContrast={setHighContrast}
      reduceMotion={reduceMotion}
      setReduceMotion={setReduceMotion}
    />
  );

  useEffect(() => {
    if (!open) return;
    const place = () => {
      const b = button.current?.getBoundingClientRect();
      if (!b) return;
      const root = document.querySelector('.aj-root')?.getBoundingClientRect();
      const pad = 8;
      const width = 240;
      const height = 220;
      const leftBound = root?.left ?? 0;
      const topBound = root?.top ?? 0;
      const rightBound = root?.right ?? window.innerWidth;
      const bottomBound = root?.bottom ?? window.innerHeight;
      if (side === 'right') {
        let left = b.right + 10;
        if (left + width > rightBound - pad) left = Math.max(leftBound + pad, b.left - width - 10);
        let top = Math.min(Math.max(b.bottom - height, topBound + pad), bottomBound - pad - height);
        setPos({ left, top });
      } else {
        let left = Math.min(Math.max(b.left, leftBound + pad), rightBound - pad - width);
        let top = b.top - height - 8;
        if (top < topBound + pad) top = Math.min(b.bottom + 8, bottomBound - pad - height);
        setPos({ left, top });
      }
    };
    place();
    const close = (e: MouseEvent) => {
      const t = e.target as Node;
      if (!panel.current?.contains(t) && !button.current?.contains(t) && !ref.current?.contains(t)) setOpen(false);
    };
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    window.addEventListener('resize', place);
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', escape);
    return () => {
      window.removeEventListener('resize', place);
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', escape);
    };
  }, [open, side]);

  const layer = typeof document !== 'undefined' ? document.querySelector('.aj-root') : null;

  return (
    <div ref={ref} className="relative">
      <Tip label="Accessibility: text size, contrast, motion" side={side}>
        <button
          ref={button}
          type="button"
          className="aj-icon-btn"
          data-active={open}
          onClick={() => setOpen(!open)}
          aria-label="Accessibility settings"
          aria-expanded={open}
        >
          <PersonStanding size={15} strokeWidth={1.7} />
        </button>
      </Tip>
      {open &&
        layer &&
        pos &&
        createPortal(
          <div
            ref={panel}
            className="aj-popover aj-scroll fixed flex flex-col gap-3 p-3"
            style={{ left: pos.left, top: pos.top, width: 240, maxHeight: 280 }}
            role="dialog"
            aria-label="Accessibility settings"
          >
            {body}
          </div>,
          layer,
        )}
    </div>
  );
}
