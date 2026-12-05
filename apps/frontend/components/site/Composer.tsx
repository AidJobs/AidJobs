'use client';

import { Search, X } from 'lucide-react';
import Link from 'next/link';
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent, type MouseEvent as ReactMouseEvent } from 'react';
import {
  filterEntries,
  groupSuggestions,
  matchingAtKinds,
  parseAtQuery,
  pickAction,
  pickStarters,
  type CatalogEntry,
  type ComposerPick,
} from '@/lib/site/composerSuggest';
import { isLandingKind, type LandingKind } from '@/lib/site/landingPaths';

const KIND_LABEL: Record<LandingKind, string> = {
  org: 'Organisation',
  country: 'Country',
  role: 'Role',
  hub: 'Hub',
  sector: 'Sector',
  function: 'Function',
};

type Props = {
  catalog: CatalogEntry[];
  remoteCount: number;
  query: string;
  onQueryChange: (value: string) => void;
  onPick: (pick: ComposerPick) => void;
  /** Phone bottom bar grows upward; desktop list column grows downward. */
  grow: 'up' | 'down';
  placeholder?: string;
};

export default function Composer({
  catalog,
  remoteCount,
  query,
  onQueryChange,
  onPick,
  grow,
  placeholder = 'Search roles, organisations, places — or @org',
}: Props) {
  const listId = useId();
  const areaRef = useRef<HTMLTextAreaElement>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);

  const at = useMemo(() => parseAtQuery(query), [query]);
  const starters = useMemo(() => pickStarters(catalog, remoteCount), [catalog, remoteCount]);
  const groups = useMemo(() => (at ? [] : groupSuggestions(catalog, query)), [at, catalog, query]);
  const atKinds = useMemo(() => (at && !at.kind ? matchingAtKinds(at.rawKind) : []), [at]);
  const atItems = useMemo(() => {
    if (!at?.kind) return [];
    return filterEntries(catalog, at.filter, at.kind).slice(0, 12);
  }, [at, catalog]);

  const empty = query.trim() === '';
  const showStarters = open && empty && starters.length > 0;
  const showGroups = open && !at && groups.length > 0;
  const showAtKinds = open && !!at && !at.kind && atKinds.length > 0;
  const showAtItems = open && !!at?.kind;
  const panelOpen = showStarters || showGroups || showAtKinds || showAtItems;

  // Data-only list for keyboard nav — no closures that touch refs (react-hooks/refs).
  type FlatItem =
    | { key: string; label: string; mode: 'entry'; entry: CatalogEntry; fromAt?: boolean }
    | { key: string; label: string; mode: 'atKind'; atKind: LandingKind };
  const flat: FlatItem[] = [];
  if (showStarters) {
    for (const s of starters) {
      flat.push({ key: `s-${s.kind}-${s.key}`, label: s.label, mode: 'entry', entry: s });
    }
  } else if (showAtKinds) {
    for (const k of atKinds) {
      flat.push({ key: `k-${k}`, label: KIND_LABEL[k], mode: 'atKind', atKind: k });
    }
  } else if (showAtItems) {
    for (const item of atItems) {
      flat.push({ key: `a-${item.kind}-${item.key}`, label: item.label, mode: 'entry', entry: item, fromAt: true });
    }
  } else if (showGroups) {
    for (const g of groups) {
      for (const item of g.items) {
        flat.push({ key: `g-${g.id}-${item.key}`, label: item.label, mode: 'entry', entry: item });
      }
    }
  }

  function applyEntry(entry: CatalogEntry, fromAt = false) {
    const pick = pickAction(entry);
    if (fromAt && at) onQueryChange(at.before);
    else if (pick.action === 'filter' || pick.action === 'work' || pick.action === 'navigate') onQueryChange('');
    else if (pick.action === 'query') onQueryChange(pick.text);
    onPick(pick);
    setOpen(false);
  }

  function runFlat(item: FlatItem) {
    if (item.mode === 'atKind') {
      onQueryChange(`${at!.before}@${item.atKind} `);
      return;
    }
    applyEntry(item.entry, item.fromAt === true);
    areaRef.current?.blur();
  }

  useEffect(() => {
    setActive(0);
  }, [query, panelOpen]);

  useEffect(() => {
    const el = areaRef.current;
    if (!el) return;
    el.style.height = '0px';
    const next = Math.min(Math.max(el.scrollHeight, 36), grow === 'up' ? 120 : 160);
    el.style.height = `${next}px`;
  }, [query, grow]);

  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', onDoc);
    return () => document.removeEventListener('mousedown', onDoc);
  }, [open]);

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      setOpen(false);
      return;
    }
    if (!panelOpen || flat.length === 0) {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        e.currentTarget.blur();
        setOpen(false);
      }
      return;
    }
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActive((i) => (i + 1) % flat.length);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActive((i) => (i - 1 + flat.length) % flat.length);
    } else if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      const item = flat[active];
      if (item) runFlat(item);
    }
  };

  const panel = !panelOpen ? null : (
    <div
      id={listId}
      className="aj-composer-panel aj-scroll"
      data-grow={grow}
      role="listbox"
      aria-label="Suggestions"
    >
      {showStarters && (
        <div className="aj-composer-starters">
          <div className="aj-option-label">Try</div>
          <div className="aj-composer-starter-row">
            {starters.map((s, i) => (
              <button
                key={`s-${s.kind}-${s.key}`}
                type="button"
                className="aj-composer-starter"
                data-active={active === i}
                role="option"
                aria-selected={active === i}
                onMouseEnter={() => setActive(i)}
                onClick={() => {
                  applyEntry(s);
                  areaRef.current?.blur();
                }}
              >
                <span className="truncate">{s.label}</span>
                <span className="aj-faint" style={{ fontVariantNumeric: 'tabular-nums' }}>
                  {s.count}
                </span>
              </button>
            ))}
          </div>
        </div>
      )}
      {showAtKinds && (
        <>
          <div className="aj-option-label">Mention</div>
          {atKinds.map((k, i) => (
            <button
              key={k}
              type="button"
              className="aj-option"
              data-active={active === i}
              role="option"
              aria-selected={active === i}
              onMouseEnter={() => setActive(i)}
              onClick={() => onQueryChange(`${at!.before}@${k} `)}
            >
              <span className="min-w-0 flex-1 truncate">@{k}</span>
              <span className="aj-faint">{KIND_LABEL[k]}</span>
            </button>
          ))}
        </>
      )}
      {showAtItems && (
        <>
          <div className="aj-option-label">
            {at!.kind && isLandingKind(at!.kind) ? KIND_LABEL[at!.kind] : 'Results'}
          </div>
          {atItems.length === 0 ? (
            <div className="aj-muted px-2 py-2">No matches with open roles</div>
          ) : (
            atItems.map((item, i) => (
              <SuggestRow
                key={`${item.kind}-${item.key}`}
                entry={item}
                active={active === i}
                onHover={() => setActive(i)}
                onPick={() => {
                  applyEntry(item, true);
                  areaRef.current?.blur();
                }}
              />
            ))
          )}
        </>
      )}
      {showGroups &&
        groups.map((g) => (
          <div key={g.id}>
            <div className="aj-option-label">{g.title}</div>
            {g.items.map((item) => {
              const idx = flat.findIndex((f) => f.key === `g-${g.id}-${item.key}`);
              return (
                <SuggestRow
                  key={`${g.id}-${item.key}`}
                  entry={item}
                  active={active === idx}
                  onHover={() => setActive(idx)}
                  onPick={() => {
                    applyEntry(item);
                    areaRef.current?.blur();
                  }}
                />
              );
            })}
          </div>
        ))}
    </div>
  );

  return (
    <div ref={rootRef} className="aj-composer relative min-w-0 flex-1" data-grow={grow}>
      {grow === 'up' && panel}
      <div className="aj-composer-field relative">
        <Search size={14} strokeWidth={1.8} className="aj-faint pointer-events-none absolute left-3 top-2.5" />
        <textarea
          ref={areaRef}
          className="aj-composer-input"
          rows={1}
          enterKeyHint="search"
          placeholder={placeholder}
          value={query}
          onChange={(e) => {
            onQueryChange(e.target.value);
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          onKeyDown={onKeyDown}
          aria-label="Search jobs"
          aria-expanded={panelOpen}
          aria-controls={panelOpen ? listId : undefined}
          aria-autocomplete="list"
        />
        {query && (
          <button
            type="button"
            className="absolute right-2 top-2 inline-flex aj-faint"
            style={{ border: 'none', background: 'transparent' }}
            onClick={() => {
              onQueryChange('');
              areaRef.current?.focus();
              setOpen(true);
            }}
            aria-label="Clear search"
          >
            <X size={14} />
          </button>
        )}
      </div>
      {grow === 'down' && panel}
    </div>
  );
}

function SuggestRow({
  entry,
  active,
  onHover,
  onPick,
}: {
  entry: CatalogEntry;
  active: boolean;
  onHover: () => void;
  onPick: () => void;
}) {
  const body = (
    <>
      <span className="min-w-0 flex-1 truncate">{entry.label}</span>
      <span className="aj-faint" style={{ fontVariantNumeric: 'tabular-nums' }}>
        {entry.count}
      </span>
    </>
  );
  if (entry.href && (entry.kind === 'hub' || entry.kind === 'function' || entry.kind === 'role')) {
    return (
      <Link
        href={entry.href}
        className="aj-option"
        data-active={active}
        role="option"
        aria-selected={active}
        onMouseEnter={onHover}
        onClick={(e: ReactMouseEvent<HTMLAnchorElement>) => {
          e.preventDefault();
          onPick();
        }}
      >
        {body}
      </Link>
    );
  }
  return (
    <button
      type="button"
      className="aj-option"
      data-active={active}
      role="option"
      aria-selected={active}
      onMouseEnter={onHover}
      onClick={onPick}
    >
      {body}
    </button>
  );
}
