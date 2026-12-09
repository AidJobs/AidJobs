'use client';

import Link from 'next/link';
import { Bookmark, Briefcase, Menu, Search } from 'lucide-react';
import { useRouter } from 'next/navigation';
import { useState, type ReactNode } from 'react';
import {
  parseRecent,
  removeRecent,
  RECENT_KEY,
  type RecentItem,
} from '@/lib/site/recentHistory';
import { MENU_DIGRAPHS } from '@/lib/site/menuDigraphs';
import { HOME_PATH } from '@/lib/site/siteUrl';
import { usePersistentState } from './SiteRoot';
import SideMenu, { type MenuEntry } from './SideMenu';
import Tip from './Tip';

/**
 * Landing chrome: existing SideMenu + main column (landing-page contract).
 * No new visual identity — same shell family as PublicSite.
 */
export default function LandingShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [saved, setSaved] = usePersistentState<string[]>('aidjobs.saved', []);
  const [recent, setRecent] = usePersistentState<RecentItem[]>(RECENT_KEY, []);

  const primary: MenuEntry[] = [
    {
      key: 'search',
      label: 'Search with AI',
      icon: <Search size={15} strokeWidth={1.8} />,
      digraph: 'AI',
      href: HOME_PATH,
    },
    {
      key: 'all',
      label: 'All open roles',
      icon: <Briefcase size={15} strokeWidth={1.8} />,
      digraph: MENU_DIGRAPHS.allOpenJobs,
      href: HOME_PATH,
    },
    {
      key: 'saved',
      label: 'Saved',
      icon: <Bookmark size={15} strokeWidth={1.8} />,
      digraph: MENU_DIGRAPHS.saved,
      count: saved.length,
      href: `${HOME_PATH}?saved=1`,
    },
  ];

  const onRecentSelect = (item: RecentItem) => {
    setDrawerOpen(false);
    if (item.type === 'job') {
      router.push(item.href);
      return;
    }
    if (item.type === 'landing') {
      router.push(item.path);
      return;
    }
    router.push(HOME_PATH);
  };

  const onRecentRemove = (item: RecentItem) => {
    setRecent(removeRecent(parseRecent(recent), item));
  };

  const onRecentToggleSave = (item: RecentItem) => {
    if (item.type !== 'job') return;
    setSaved(
      saved.includes(item.id) ? saved.filter((id) => id !== item.id) : [...saved, item.id],
    );
  };

  return (
    <div className="flex h-full min-h-0">
      <SideMenu
        primary={primary}
        sections={[]}
        drawerSections={[]}
        recent={parseRecent(recent)}
        onRecentSelect={onRecentSelect}
        onRecentRemove={onRecentRemove}
        onRecentToggleSave={onRecentToggleSave}
        savedIds={saved}
        drawerOpen={drawerOpen}
        onCloseDrawer={() => setDrawerOpen(false)}
        homeHref={HOME_PATH}
      />
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <div
          className="flex shrink-0 items-center gap-2 border-b px-3 py-2 lg:hidden aj-hair"
          style={{ background: 'var(--surface)' }}
        >
          <Tip label="Menu">
            <button
              type="button"
              className="aj-icon-btn shrink-0"
              onClick={() => setDrawerOpen(true)}
              aria-label="Open menu"
            >
              <Menu size={16} strokeWidth={1.8} />
            </button>
          </Tip>
          <Link
            href={HOME_PATH}
            className="aj-muted min-w-0 truncate text-sm no-underline"
            style={{ color: 'var(--text-2)' }}
          >
            Search with AI
          </Link>
        </div>
        <div className="aj-scroll min-h-0 flex-1">{children}</div>
      </div>
    </div>
  );
}
