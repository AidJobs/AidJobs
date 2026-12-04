'use client';

import Link from 'next/link';
import { ChevronRight, Info, PanelLeftClose, PanelLeftOpen, X } from 'lucide-react';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import BrandLogo from './BrandLogo';
import { AccessibilityPanel, ThemeToggle } from './SettingsPanel';
import { usePersistentState } from './SiteRoot';
import Tip from './Tip';

export type MenuEntry = {
  key: string;
  label: string;
  icon: ReactNode;
  count?: number;
  active?: boolean;
  href?: string;
  onSelect?: () => void;
};

export type MenuSection = {
  title: string;
  icon?: ReactNode;
  hint?: string;
  entries: MenuEntry[];
  footer?: ReactNode;
  defaultOpen?: boolean;
};

type Props = {
  primary: MenuEntry[];
  sections?: MenuSection[];
  /** Sections for the phone drawer when they differ from the desktop column. */
  drawerSections?: MenuSection[];
  collapsed: boolean;
  onToggleCollapsed: () => void;
  drawerOpen: boolean;
  onCloseDrawer: () => void;
  homeHref: string;
};

/** Layout box 86 (−10% from 96); collapsed paints at 57 (−10% from 63). Rail stays 64. */
const LOGO_BOX = 86;
const LOGO_COLLAPSED = 57;
const LOGO_SCALE_COLLAPSED = LOGO_COLLAPSED / LOGO_BOX;
const MENU_WIDTH_MS = 160;
/** Logo band + toggle under it at a fixed top — toggle must not jump between states. */
const BRAND_TOP = 8;
const TOGGLE_SIZE = 28;
const TOGGLE_TOP = BRAND_TOP + LOGO_BOX + 4;
const HEADER_HEIGHT = TOGGLE_TOP + TOGGLE_SIZE + 8;

function Entry({ entry, onAfterSelect }: { entry: MenuEntry; onAfterSelect: () => void }) {
  const label = entry.count !== undefined ? `${entry.label}, ${entry.count}` : entry.label;
  const inner = (
    <>
      <span className="aj-nav-icon flex h-4 w-4 shrink-0 items-center justify-center">{entry.icon}</span>
      <span className="aj-nav-label min-w-0 truncate">{entry.label}</span>
      {entry.count !== undefined && <span className="aj-count">{entry.count}</span>}
    </>
  );
  const common = {
    className: 'aj-nav',
    'data-active': entry.active ? 'true' : 'false',
    'aria-label': label,
    'aria-current': entry.active ? ('page' as const) : undefined,
  };
  const node = entry.href ? (
    <Link href={entry.href} {...common} onClick={onAfterSelect}>
      {inner}
    </Link>
  ) : (
    <button
      type="button"
      {...common}
      onClick={() => {
        entry.onSelect?.();
        onAfterSelect();
      }}
    >
      {inner}
    </button>
  );
  return (
    <Tip label={entry.count !== undefined ? `${entry.label} · ${entry.count}` : entry.label} side="right">
      <span className="block w-full">{node}</span>
    </Tip>
  );
}

/** A section as one icon on the collapsed rail; tapping it opens its options beside the rail. */
function RailSection({ section }: { section: MenuSection }) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ left: number; top: number } | null>(null);
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const active = section.entries.some((e) => e.active);

  useEffect(() => {
    if (!open) return;
    const b = button.current?.getBoundingClientRect();
    if (b) {
      const height = Math.min(window.innerHeight * 0.7, 56 + section.entries.length * 38);
      setPos({ left: b.right + 10, top: Math.max(8, Math.min(b.top - 8, window.innerHeight - height - 8)) });
    }
    const outside = (e: MouseEvent) => {
      const t = e.target as Node;
      if (!panel.current?.contains(t) && !button.current?.contains(t)) setOpen(false);
    };
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false);
        button.current?.focus();
      }
    };
    document.addEventListener('mousedown', outside);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('mousedown', outside);
      document.removeEventListener('keydown', escape);
    };
  }, [open, section.entries.length]);

  const layer = typeof document !== 'undefined' ? document.querySelector('.aj-root') : null;

  return (
    <>
      <Tip label={open ? section.title : `${section.title}: ${section.entries.length} options`} side="right">
        <span className="block w-full">
          <button
            ref={button}
            type="button"
            className="aj-nav"
            data-active={active || open ? 'true' : 'false'}
            onClick={() => setOpen(!open)}
            aria-label={section.title}
            aria-haspopup="menu"
            aria-expanded={open}
          >
            <span className="aj-nav-icon flex h-4 w-4 shrink-0 items-center justify-center">{section.icon}</span>
            <span className="aj-nav-label" style={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0 0 0 0)' }}>{section.title}</span>
          </button>
        </span>
      </Tip>
      {open &&
        layer &&
        pos &&
        createPortal(
          <div ref={panel} className="aj-popover aj-scroll fixed" style={{ left: pos.left, top: pos.top, width: 260, maxHeight: '70vh' }} role="menu" aria-label={section.title}>
            <div className="aj-section-label" style={{ padding: '6px 8px 6px' }}>
              {section.title}
            </div>
            {section.hint && (
              <div className="aj-faint px-2 pb-2" style={{ fontSize: 11 }}>
                {section.hint}
              </div>
            )}
            <div className="flex flex-col gap-0.5">
              {section.entries.map((e) =>
                e.href ? (
                  <Link key={e.key} href={e.href} className="aj-nav" data-active={e.active ? 'true' : 'false'} role="menuitem" onClick={() => setOpen(false)}>
                    <span className="aj-nav-icon flex h-4 w-4 shrink-0 items-center justify-center">{e.icon}</span>
                    <span className="aj-nav-label min-w-0 truncate">{e.label}</span>
                  </Link>
                ) : (
                  <button
                    key={e.key}
                    type="button"
                    className="aj-nav"
                    data-active={e.active ? 'true' : 'false'}
                    role="menuitem"
                    onClick={() => {
                      e.onSelect?.();
                      setOpen(false);
                    }}
                  >
                    <span className="aj-nav-icon flex h-4 w-4 shrink-0 items-center justify-center">{e.icon}</span>
                    <span className="aj-nav-label min-w-0 truncate">{e.label}</span>
                    {e.count !== undefined && <span className="aj-count">{e.count}</span>}
                  </button>
                ),
              )}
            </div>
          </div>,
          layer,
        )}
    </>
  );
}

function MenuBody({ props, collapsed, desktopRail }: { props: Props; collapsed: boolean; desktopRail: boolean }) {
  const [openSections, setOpenSections] = usePersistentState<Record<string, boolean>>('aidjobs.menuSections', {});
  const after = props.onCloseDrawer;
  const isOpen = (s: MenuSection) => openSections[s.title] ?? s.defaultOpen ?? true;
  const railSections = props.sections?.filter((s) => s.icon && s.entries.length > 0) ?? [];

  return (
    <div className="flex h-full flex-col">
      {/*
        Logo left-aligned; toggle always under the logo box in the 64px column (same top/left
        expanded or collapsed — no up/down jump). Scale only changes painted size.
      */}
      <div className="aj-menu-brand relative shrink-0" style={{ height: HEADER_HEIGHT }}>
        <Link
          href={props.homeHref}
          className="aj-menu-brand-link absolute"
          aria-label="AidJobs home"
          style={{
            color: 'var(--text)',
            textDecoration: 'none',
            top: BRAND_TOP,
            left: 4,
            width: LOGO_BOX,
            height: LOGO_BOX,
          }}
        >
          <BrandLogo
            size={LOGO_BOX}
            scale={collapsed ? LOGO_SCALE_COLLAPSED : 1}
            scaleDurationMs={MENU_WIDTH_MS}
          />
        </Link>
        {desktopRail && (
          <span
            className="aj-menu-toggle absolute hidden lg:inline-flex"
            style={{ top: TOGGLE_TOP, left: (64 - TOGGLE_SIZE) / 2 }}
          >
            <Tip label={collapsed ? 'Expand menu' : 'Collapse menu'} side="right">
              <button
                type="button"
                className="aj-icon-btn"
                style={{ border: 'none', width: TOGGLE_SIZE, height: TOGGLE_SIZE }}
                onClick={props.onToggleCollapsed}
                aria-label={collapsed ? 'Expand menu' : 'Collapse menu'}
              >
                {collapsed ? <PanelLeftOpen size={15} strokeWidth={1.7} /> : <PanelLeftClose size={15} strokeWidth={1.7} />}
              </button>
            </Tip>
          </span>
        )}
        {!desktopRail && (
          <span className="absolute right-3 top-3 lg:hidden">
            <button type="button" className="aj-icon-btn" style={{ border: 'none', width: 28, height: 28 }} onClick={props.onCloseDrawer} aria-label="Close menu">
              <X size={15} strokeWidth={1.7} />
            </button>
          </span>
        )}
      </div>

      <nav className="aj-scroll flex-1 px-0 pb-3" aria-label="Main">
        <div className="flex flex-col gap-0.5">
          {props.primary.map((e) => (
            <Entry key={e.key} entry={e} onAfterSelect={after} />
          ))}
        </div>

        {/* Both trees stay mounted; CSS shows one. Avoids remount mid-width animation. */}
        {railSections.length > 0 && (
          <div className="aj-menu-rail-sections mt-2 flex flex-col gap-0.5 border-t pt-2 aj-hair">
            {railSections.map((s) => (
              <RailSection key={s.title} section={s} />
            ))}
          </div>
        )}
        {props.sections && props.sections.length > 0 && (
          <div className="aj-menu-full-sections">
            {props.sections.map((s) => (
              <div key={s.title}>
                <div className="aj-section-label flex items-center gap-1">
                  <button
                    type="button"
                    className="flex flex-1 items-center gap-1"
                    style={{ border: 'none', background: 'transparent', padding: 0, font: 'inherit', color: 'inherit', letterSpacing: 'inherit', textTransform: 'inherit', cursor: 'pointer' }}
                    onClick={() => setOpenSections({ ...openSections, [s.title]: !isOpen(s) })}
                    aria-expanded={isOpen(s)}
                  >
                    <ChevronRight size={11} strokeWidth={2.2} style={{ transform: isOpen(s) ? 'rotate(90deg)' : 'none', transition: 'transform 120ms ease' }} />
                    {s.title}
                    {!isOpen(s) && (
                      <span className="ml-auto" style={{ textTransform: 'none', letterSpacing: 0 }}>
                        {s.entries.length}
                      </span>
                    )}
                  </button>
                  {s.hint && (
                    <Tip label={s.hint} side="right">
                      <span className="inline-flex" tabIndex={0} aria-label={s.hint}>
                        <Info size={11} strokeWidth={2} />
                      </span>
                    </Tip>
                  )}
                </div>
                {isOpen(s) && (
                  <>
                    <div className="flex flex-col gap-0.5">
                      {s.entries.map((e) => (
                        <Entry key={e.key} entry={e} onAfterSelect={after} />
                      ))}
                    </div>
                    {s.footer}
                  </>
                )}
              </div>
            ))}
          </div>
        )}
      </nav>

      <div className={`aj-menu-footer flex items-center gap-1 border-t px-3 py-3 aj-hair ${collapsed ? 'flex-col' : ''}`}>
        <ThemeToggle side={collapsed ? 'right' : 'top'} />
        <AccessibilityPanel side={collapsed ? 'right' : 'top'} />
      </div>
    </div>
  );
}

/** Desktop: a column that collapses to an icon rail. Phone: a drawer from the left. */
export default function SideMenu(props: Props) {
  return (
    <>
      <aside
        className="aj-menu hidden h-full shrink-0 border-r lg:block aj-hair"
        data-collapsed={props.collapsed ? 'true' : 'false'}
        style={{
          width: props.collapsed ? 64 : 248,
          background: 'var(--surface)',
          transition: `width ${MENU_WIDTH_MS}ms ease`,
          overflow: 'hidden',
        }}
      >
        <MenuBody props={props} collapsed={props.collapsed} desktopRail />
      </aside>
      {props.drawerOpen && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <div className="absolute inset-0" style={{ background: 'var(--scrim)' }} onClick={props.onCloseDrawer} aria-hidden />
          <aside className="aj-menu absolute inset-y-0 left-0 w-[84%] max-w-[300px]" data-collapsed="false" style={{ background: 'var(--surface)', borderRadius: '0 24px 24px 0' }} aria-label="Menu">
            <MenuBody props={{ ...props, sections: props.drawerSections ?? props.sections }} collapsed={false} desktopRail={false} />
          </aside>
        </div>
      )}
    </>
  );
}
