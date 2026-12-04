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

const LOGO_EXPANDED = 72;
const LOGO_COLLAPSED = 48;
const MENU_WIDTH_MS = 160;
const RAIL_WIDTH = 64;
const MENU_EXPANDED = 248;

function Entry({ entry, collapsed, onAfterSelect }: { entry: MenuEntry; collapsed: boolean; onAfterSelect: () => void }) {
  const inner = (
    <>
      <span className="flex h-4 w-4 shrink-0 items-center justify-center">{entry.icon}</span>
      {!collapsed && <span className="min-w-0 truncate">{entry.label}</span>}
      {!collapsed && entry.count !== undefined && <span className="aj-count">{entry.count}</span>}
    </>
  );
  const common = {
    className: 'aj-nav',
    'data-active': entry.active ? 'true' : 'false',
    'aria-label': entry.count !== undefined ? `${entry.label}, ${entry.count}` : entry.label,
    'aria-current': entry.active ? ('page' as const) : undefined,
  };
  const node = entry.href ? (
    <Link href={entry.href} {...common} onClick={onAfterSelect} style={collapsed ? { justifyContent: 'center', padding: 0 } : undefined}>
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
      style={collapsed ? { justifyContent: 'center', padding: 0 } : undefined}
    >
      {inner}
    </button>
  );
  if (!collapsed) return node;
  return (
    <Tip label={entry.count !== undefined ? `${entry.label} · ${entry.count}` : entry.label} side="right">
      <span className="flex w-full justify-center px-2">{node}</span>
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
        <span className="flex w-full justify-center px-2">
          <button
            ref={button}
            type="button"
            className="aj-nav"
            data-active={active || open ? 'true' : 'false'}
            style={{ justifyContent: 'center', padding: 0 }}
            onClick={() => setOpen(!open)}
            aria-label={section.title}
            aria-haspopup="menu"
            aria-expanded={open}
          >
            <span className="flex h-4 w-4 shrink-0 items-center justify-center">{section.icon}</span>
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
                    <span className="flex h-4 w-4 shrink-0 items-center justify-center">{e.icon}</span>
                    <span className="min-w-0 truncate">{e.label}</span>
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
                    <span className="flex h-4 w-4 shrink-0 items-center justify-center">{e.icon}</span>
                    <span className="min-w-0 truncate">{e.label}</span>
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
  const logoPx = collapsed ? LOGO_COLLAPSED : LOGO_EXPANDED;

  return (
    <div className="flex h-full min-w-0 flex-col overflow-hidden">
      <div className={`flex shrink-0 ${collapsed ? 'flex-col items-center gap-1 px-1 pt-3 pb-2' : 'items-center justify-between gap-2 px-3 pt-3 pb-2'}`}>
        <Link
          href={props.homeHref}
          aria-label="AidJobs home"
          className="block shrink-0 overflow-hidden"
          style={{
            color: 'var(--text)',
            textDecoration: 'none',
            width: logoPx,
            height: logoPx,
            transition: `width ${MENU_WIDTH_MS}ms ease, height ${MENU_WIDTH_MS}ms ease`,
          }}
        >
          <BrandLogo size={LOGO_EXPANDED} scale={logoPx / LOGO_EXPANDED} scaleDurationMs={MENU_WIDTH_MS} />
        </Link>
        {desktopRail && (
          <Tip label={collapsed ? 'Expand menu' : 'Collapse menu'} side={collapsed ? 'right' : 'bottom'}>
            <button
              type="button"
              className="aj-icon-btn shrink-0"
              style={{ border: 'none', width: 28, height: 28 }}
              onClick={props.onToggleCollapsed}
              aria-label={collapsed ? 'Expand menu' : 'Collapse menu'}
            >
              {collapsed ? <PanelLeftOpen size={15} strokeWidth={1.7} /> : <PanelLeftClose size={15} strokeWidth={1.7} />}
            </button>
          </Tip>
        )}
        {!desktopRail && (
          <button type="button" className="aj-icon-btn shrink-0 lg:hidden" style={{ border: 'none', width: 28, height: 28 }} onClick={props.onCloseDrawer} aria-label="Close menu">
            <X size={15} strokeWidth={1.7} />
          </button>
        )}
      </div>

      <nav className="aj-scroll min-w-0 flex-1 px-2 pb-3" aria-label="Main" style={{ overflowX: 'hidden' }}>
        <div className="flex flex-col gap-0.5">
          {props.primary.map((e) => (
            <Entry key={e.key} entry={e} collapsed={collapsed} onAfterSelect={after} />
          ))}
        </div>
        {collapsed && props.sections && props.sections.some((s) => s.icon) && (
          <div className="mt-2 flex flex-col gap-0.5 border-t pt-2 aj-hair">
            {props.sections
              .filter((s) => s.icon && s.entries.length > 0)
              .map((s) => (
                <RailSection key={s.title} section={s} />
              ))}
          </div>
        )}
        {!collapsed &&
          props.sections?.map((s) => (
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
                      <Entry key={e.key} entry={e} collapsed={false} onAfterSelect={after} />
                    ))}
                  </div>
                  {s.footer}
                </>
              )}
            </div>
          ))}
      </nav>

      <div className={`flex items-center gap-1 border-t px-3 py-3 aj-hair ${collapsed ? 'flex-col' : ''}`}>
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
        className="aj-menu hidden h-full min-w-0 shrink-0 border-r lg:block aj-hair"
        data-collapsed={props.collapsed ? 'true' : 'false'}
        style={{
          width: props.collapsed ? RAIL_WIDTH : MENU_EXPANDED,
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
          <aside className="aj-menu absolute inset-y-0 left-0 w-[84%] max-w-[300px] overflow-hidden" data-collapsed="false" style={{ background: 'var(--surface)', borderRadius: '0 24px 24px 0' }} aria-label="Menu">
            <MenuBody props={{ ...props, sections: props.drawerSections ?? props.sections }} collapsed={false} desktopRail={false} />
          </aside>
        </div>
      )}
    </>
  );
}
