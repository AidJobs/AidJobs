'use client';

import Link from 'next/link';
import { ChevronRight, Clock, History, Info, MapPin, MoreVertical, PanelLeftClose, PanelLeftOpen, Search, X } from 'lucide-react';
import AidJobsLogo from '@/components/AidJobsLogo';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { AboutPrivacyPanel, AccessibilityPanel, ThemeToggle } from './SettingsPanel';
import { MENU_COLLAPSED_KEY } from '@/lib/site/siteBootPrefs';
import {
  RECENT_EMPTY_COPY,
  recentIdentityKey,
  recentRowHint,
  recentRowLabel,
  type RecentItem,
} from '@/lib/site/recentHistory';
import { bootInitialPersistent, usePersistentState } from './SiteRoot';
import Tip from './Tip';

export type MenuEntry = {
  key: string;
  label: string;
  icon: ReactNode;
  /** Two-letter mark on the collapsed rail (expanded still uses icon + label). */
  digraph?: string;
  count?: number;
  active?: boolean;
  href?: string;
  onSelect?: () => void;
};

export type MenuSection = {
  title: string;
  icon?: ReactNode;
  /** Two-letter mark on the collapsed rail section button. */
  digraph?: string;
  hint?: string;
  entries: MenuEntry[];
  footer?: ReactNode;
  defaultOpen?: boolean;
};

function DigraphMark({ letters }: { letters: string }) {
  return (
    <span className="aj-digraph" aria-hidden>
      {letters}
    </span>
  );
}

type Props = {
  primary: MenuEntry[];
  sections?: MenuSection[];
  /** Sections for the phone drawer when they differ from the desktop column. */
  drawerSections?: MenuSection[];
  /** UX-32 Recent — desktop expanded menu only (not collapsed rail, not phone drawer). */
  recent?: RecentItem[];
  onRecentSelect?: (item: RecentItem) => void;
  /** Remove one Recent row (not the whole list). */
  onRecentRemove?: (item: RecentItem) => void;
  /** Toggle Saved for a Recent job row (same aidjobs.saved as the bookmark). */
  onRecentToggleSave?: (item: RecentItem) => void;
  /** Job ids currently in Saved — for the Recent context menu label. */
  savedIds?: string[];
  drawerOpen: boolean;
  onCloseDrawer: () => void;
  homeHref: string;
};

type MenuBodyProps = Props & {
  collapsed: boolean;
  onToggleCollapsed: () => void;
  /** False for phone drawer even though drawer body renders expanded. */
  showRecent: boolean;
};

function RecentRowIcon({ item }: { item: RecentItem }) {
  if (item.type === 'landing') return <MapPin size={14} strokeWidth={1.8} aria-hidden />;
  // History — distinct from All open jobs (Briefcase) and Saved (Bookmark).
  if (item.type === 'job') return <History size={14} strokeWidth={1.8} aria-hidden />;
  return <Search size={14} strokeWidth={1.8} aria-hidden />;
}

type RecentMenu = { item: RecentItem; x: number; y: number };

function placeRecentMenu(x: number, y: number, width = 180, height = 88): { left: number; top: number } {
  const edge = 8;
  const vw = typeof window !== 'undefined' ? window.innerWidth : 1200;
  const vh = typeof window !== 'undefined' ? window.innerHeight : 800;
  return {
    left: Math.max(edge, Math.min(x, vw - width - edge)),
    top: Math.max(edge, Math.min(y, vh - height - edge)),
  };
}

function RecentBlock({
  items,
  onSelect,
  onRemove,
  onToggleSave,
  savedIds,
  onAfterSelect,
}: {
  items: RecentItem[];
  onSelect?: (item: RecentItem) => void;
  onRemove?: (item: RecentItem) => void;
  onToggleSave?: (item: RecentItem) => void;
  savedIds?: string[];
  onAfterSelect: () => void;
}) {
  const [menu, setMenu] = useState<RecentMenu | null>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const openKey = menu ? recentIdentityKey(menu.item) : null;

  useEffect(() => {
    if (!menu) return;
    const close = (e: MouseEvent) => {
      const t = e.target as Node | null;
      if (menuRef.current?.contains(t)) return;
      // Let the More button toggle (mousedown would otherwise close before click).
      if (t instanceof Element && t.closest('.aj-recent-more')) return;
      setMenu(null);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMenu(null);
    };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', onKey);
    };
  }, [menu]);

  const openAt = (item: RecentItem, x: number, y: number) => {
    const pos = placeRecentMenu(x, y);
    setMenu({ item, x: pos.left, y: pos.top });
  };

  const layer = typeof document !== 'undefined' ? document.querySelector('.aj-root') : null;

  return (
    <div className="mt-2 border-t pt-2 aj-hair" data-testid="aj-recent">
      <div className="aj-section-label flex items-center gap-1">
        <Clock size={11} strokeWidth={2} aria-hidden />
        Recent
      </div>
      {items.length === 0 ? (
        <p className="aj-muted m-0 px-2 py-1.5 text-xs leading-snug">{RECENT_EMPTY_COPY}</p>
      ) : (
        <div className="flex flex-col gap-0.5">
          {items.map((item) => {
            const label = recentRowLabel(item);
            const hint = recentRowHint(item);
            const key = recentIdentityKey(item);
            const moreOpen = openKey === key;
            return (
              <div
                key={key}
                className="aj-recent-row"
                onContextMenu={(e) => {
                  e.preventDefault();
                  openAt(item, e.clientX, e.clientY);
                }}
              >
                <button
                  type="button"
                  className="aj-nav"
                  aria-label={`${label}, ${hint}`}
                  onClick={() => {
                    onSelect?.(item);
                    onAfterSelect();
                  }}
                >
                  <span className="flex h-4 w-4 shrink-0 items-center justify-center">
                    <RecentRowIcon item={item} />
                  </span>
                  <span className="min-w-0 flex-1 truncate">{label}</span>
                  <span className="aj-faint shrink-0 text-[0.7rem]">{hint}</span>
                </button>
                <Tip label="More" side="right">
                  <button
                    type="button"
                    className="aj-recent-more"
                    aria-label="More"
                    aria-haspopup="menu"
                    aria-expanded={moreOpen}
                    data-testid="aj-recent-more"
                    onClick={(e) => {
                      e.preventDefault();
                      e.stopPropagation();
                      if (moreOpen) {
                        setMenu(null);
                        return;
                      }
                      const r = e.currentTarget.getBoundingClientRect();
                      openAt(item, r.right - 180, r.bottom + 4);
                    }}
                  >
                    <MoreVertical size={14} strokeWidth={1.8} aria-hidden />
                  </button>
                </Tip>
              </div>
            );
          })}
        </div>
      )}
      {menu &&
        layer &&
        createPortal(
          <div
            ref={menuRef}
            role="menu"
            className="aj-recent-menu"
            style={{ left: menu.x, top: menu.y }}
            data-testid="aj-recent-menu"
          >
            {menu.item.type === 'job' && (
              <button
                type="button"
                role="menuitem"
                className="aj-recent-menu-item"
                onClick={() => {
                  onToggleSave?.(menu.item);
                  setMenu(null);
                }}
              >
                {savedIds?.includes(menu.item.id) ? 'Remove from Saved' : 'Save'}
              </button>
            )}
            <button
              type="button"
              role="menuitem"
              className="aj-recent-menu-item"
              onClick={() => {
                onRemove?.(menu.item);
                setMenu(null);
              }}
            >
              Remove
            </button>
          </div>,
          layer,
        )}
    </div>
  );
}

function Entry({ entry, collapsed, onAfterSelect }: { entry: MenuEntry; collapsed: boolean; onAfterSelect: () => void }) {
  const mark =
    collapsed && entry.digraph ? (
      <DigraphMark letters={entry.digraph} />
    ) : (
      <span className="flex h-4 w-4 shrink-0 items-center justify-center">{entry.icon}</span>
    );
  const inner = (
    <>
      {mark}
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
    <Link href={entry.href} {...common} onClick={onAfterSelect} style={collapsed ? { justifyContent: 'center' } : undefined}>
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
      style={collapsed ? { justifyContent: 'center' } : undefined}
    >
      {inner}
    </button>
  );
  if (!collapsed) return node;
  return (
    <Tip label={entry.count !== undefined ? `${entry.label} · ${entry.count}` : entry.label} side="right">
      <span className="block w-full">{node}</span>
    </Tip>
  );
}

type RailPos = { left: number; top: number; maxHeight: number };

/** Keep a fixed flyout inside the viewport (and `.aj-root` if it clips) with room to scroll. */
export function placeRailPanel(anchor: DOMRect, estimateHeight: number): RailPos {
  const root = document.querySelector('.aj-root')?.getBoundingClientRect();
  const pad = 8;
  const leftBound = root?.left ?? 0;
  const topBound = root?.top ?? 0;
  const rightBound = root?.right ?? window.innerWidth;
  const bottomBound = root?.bottom ?? window.innerHeight;
  const width = 260;
  let left = anchor.right + 10;
  if (left + width > rightBound - pad) left = Math.max(leftBound + pad, anchor.left - width - 10);

  // Prefer top-aligned with the icon; if that leaves too little room below, shift up.
  const idealTop = anchor.top - 8;
  const spaceBelowIdeal = bottomBound - pad - Math.max(idealTop, topBound + pad);
  const maxHeight = Math.max(120, Math.min(estimateHeight, spaceBelowIdeal > 160 ? spaceBelowIdeal : bottomBound - topBound - pad * 2));
  let top = Math.min(Math.max(idealTop, topBound + pad), bottomBound - pad - maxHeight);
  return { left, top, maxHeight };
}

/** A section as one icon on the collapsed rail; tapping it opens its options beside the rail. */
function RailSection({ section }: { section: MenuSection }) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<RailPos | null>(null);
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const active = section.entries.some((e) => e.active);

  useEffect(() => {
    if (!open) return;
    const place = () => {
      const b = button.current?.getBoundingClientRect();
      if (!b) return;
      // Hint stays on expanded-menu Info tip only — not in the collapsed pop-out body.
      const estimate = Math.min(window.innerHeight * 0.7, 56 + section.entries.length * 38);
      setPos(placeRailPanel(b, estimate));
    };
    place();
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
    window.addEventListener('resize', place);
    document.addEventListener('mousedown', outside);
    document.addEventListener('keydown', escape);
    return () => {
      window.removeEventListener('resize', place);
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
            style={{ justifyContent: 'center' }}
            onClick={() => setOpen(!open)}
            aria-label={section.title}
            aria-haspopup="menu"
            aria-expanded={open}
          >
            {section.digraph ? (
              <DigraphMark letters={section.digraph} />
            ) : (
              <span className="flex h-4 w-4 shrink-0 items-center justify-center">{section.icon}</span>
            )}
          </button>
        </span>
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
            aria-label={section.title}
          >
            <div className="aj-section-label" style={{ padding: '6px 8px 6px' }}>
              {section.title}
            </div>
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

function MenuBody({ props, collapsed }: { props: MenuBodyProps; collapsed: boolean }) {
  const [openSections, setOpenSections] = usePersistentState<Record<string, boolean>>('aidjobs.menuSections', {});
  const after = props.onCloseDrawer;
  /** First load / unset: closed. Collapse↔expand keeps the user's stored open/closed state. */
  const isOpen = (s: MenuSection) => openSections[s.title] ?? s.defaultOpen ?? false;
  const showRecent = props.showRecent && !collapsed;
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className={`flex shrink-0 items-center ${collapsed ? 'justify-center' : 'justify-between'} px-3 pb-2 pt-4`}>
        <Link href={props.homeHref} className="flex items-center gap-2" aria-label="AidJobs home" style={{ color: 'var(--text)', textDecoration: 'none' }}>
          <AidJobsLogo starSize={collapsed ? 21 : 22} showWordmark={!collapsed} wordmarkSize={17} />
        </Link>
        {!collapsed && (
          <span className="hidden lg:inline-flex">
            <Tip label="Collapse menu" side="bottom">
              <button type="button" className="aj-icon-btn" style={{ border: 'none', width: 28, height: 28 }} onClick={props.onToggleCollapsed} aria-label="Collapse menu">
                <PanelLeftClose size={15} strokeWidth={1.7} />
              </button>
            </Tip>
          </span>
        )}
        <span className="lg:hidden">
          <button type="button" className="aj-icon-btn" style={{ border: 'none', width: 28, height: 28 }} onClick={props.onCloseDrawer} aria-label="Close menu">
            <X size={15} strokeWidth={1.7} />
          </button>
        </span>
      </div>

      {collapsed && (
        <div className="flex shrink-0 justify-center pb-2">
          <Tip label="Expand menu" side="right">
            <button type="button" className="aj-icon-btn" style={{ border: 'none', width: 28, height: 28 }} onClick={props.onToggleCollapsed} aria-label="Expand menu">
              <PanelLeftOpen size={15} strokeWidth={1.7} />
            </button>
          </Tip>
        </div>
      )}

      <nav className="aj-scroll min-h-0 flex-1 px-2 pb-3" aria-label="Main">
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
        {!collapsed && props.sections && props.sections.length > 0 && (
          <div className="mt-2 border-t pt-1 aj-hair">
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
                    {!isOpen(s) && <span className="ml-auto" style={{ textTransform: 'none', letterSpacing: 0 }}>{s.entries.length}</span>}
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
          </div>
        )}
        {showRecent && (
          <RecentBlock
            items={props.recent ?? []}
            onSelect={props.onRecentSelect}
            onRemove={props.onRecentRemove}
            onToggleSave={props.onRecentToggleSave}
            savedIds={props.savedIds}
            onAfterSelect={after}
          />
        )}
      </nav>

      <div
        className={`mt-auto flex shrink-0 ${collapsed ? 'flex-col' : ''} items-center gap-1 border-t px-3 py-3 aj-hair`}
      >
        <AboutPrivacyPanel side={collapsed ? 'right' : 'top'} />
        <ThemeToggle side={collapsed ? 'right' : 'top'} />
        <AccessibilityPanel side={collapsed ? 'right' : 'top'} />
      </div>
    </div>
  );
}

function syncRootMenuAttr(collapsed: boolean) {
  const root = document.querySelector('.aj-root');
  if (!root) return;
  if (collapsed) root.setAttribute('data-menu', 'collapsed');
  else root.removeAttribute('data-menu');
}

/** Desktop: a column that collapses to an icon rail. Phone: a drawer from the left. */
export default function SideMenu(props: Props) {
  const [collapsed, setCollapsed] = usePersistentState<boolean>(
    MENU_COLLAPSED_KEY,
    bootInitialPersistent(MENU_COLLAPSED_KEY, (p) => p.menuCollapsed, false),
  );
  const toggleCollapsed = () => {
    const next = !collapsed;
    setCollapsed(next);
    syncRootMenuAttr(next);
  };
  const bodyProps: MenuBodyProps = {
    ...props,
    collapsed,
    onToggleCollapsed: toggleCollapsed,
    showRecent: false,
  };

  return (
    <>
      <aside
        className="aj-menu hidden h-full min-h-0 shrink-0 overflow-hidden border-r lg:block aj-hair"
        style={{ width: collapsed ? 64 : 248, background: 'var(--surface)' }}
      >
        {/* Full-height column + min-h-0 (scroll) so theme/a11y stay at the rail bottom */}
        <div className="flex h-full min-h-0 w-full flex-col">
          <MenuBody props={{ ...bodyProps, showRecent: true }} collapsed={collapsed} />
        </div>
      </aside>
      {props.drawerOpen && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <div className="absolute inset-0" style={{ background: 'var(--scrim)' }} onClick={props.onCloseDrawer} aria-hidden />
          <aside className="absolute inset-y-0 left-0 flex w-[84%] max-w-[300px] flex-col overflow-hidden" style={{ background: 'var(--surface)', borderRadius: '0 24px 24px 0' }} aria-label="Menu">
            <MenuBody
              props={{ ...bodyProps, sections: props.drawerSections ?? props.sections, showRecent: false }}
              collapsed={false}
            />
          </aside>
        </div>
      )}
    </>
  );
}
