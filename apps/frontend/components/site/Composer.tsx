'use client';

import { ArrowRight, ChevronLeft, ChevronRight, X } from 'lucide-react';
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import {
  activeAtQuery,
  backspace,
  DEMO_SCRIPTS,
  emptyDraft,
  insertMention,
  isDirty,
  setTailText,
  type CommitSnapshot,
  type ComposerDraft,
  type DemoStep,
} from '@/lib/site/composerDraft';
import {
  filterEntries,
  groupSuggestions,
  matchingAtKinds,
  pickAction,
  withFacetCounts,
  type AtKind,
  type CatalogEntry,
} from '@/lib/site/composerSuggest';

const KIND_LABEL: Record<AtKind, string> = {
  org: 'Organisation',
  country: 'Country',
  role: 'Role',
  hub: 'Hub',
  sector: 'Sector',
  function: 'Function',
  state: 'State',
  contract: 'Contract',
  work: 'Work style',
};

/** A11: AI cue in the field — list/results stay the indexable body. */
const DEFAULT_PLACEHOLDER = 'Search with AI — or type @ for org, country…';

type Props = {
  catalog: CatalogEntry[];
  /** Active discovery facets (hard filters + committed) for honest suggestion counts. */
  activeFacets?: Record<string, Record<string, number>> | null;
  draft: ComposerDraft;
  committed: CommitSnapshot | null;
  onDraftChange: (draft: ComposerDraft) => void;
  onCommit: () => void;
  onClear: () => void;
  grow: 'up' | 'down';
  placeholder?: string;
};

export default function Composer({
  catalog,
  activeFacets = null,
  draft,
  committed,
  onDraftChange,
  onCommit,
  onClear,
  grow,
  placeholder = DEFAULT_PLACEHOLDER,
}: Props) {
  const listId = useId();
  const areaRef = useRef<HTMLTextAreaElement>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [forwardKind, setForwardKind] = useState<AtKind | null>(null);
  const [demoPaused, setDemoPaused] = useState(false);
  const [focused, setFocused] = useState(false);
  const [demoScript, setDemoScript] = useState(0);
  const [demoVisible, setDemoVisible] = useState<DemoStep[]>([]);

  const empty = draft.segments.length === 0 && draft.tailText.trim() === '';
  const dirty = isDirty(draft, committed);
  /** Demos pause while focused; resume on blur if the field is still empty (no permanent cancel on click-away). */
  const showDemo = empty && !demoPaused && !focused;

  const liveCatalog = useMemo(() => {
    const committedOn = !!(committed && (committed.text.trim() || committed.mentions.length));
    if (!committedOn) return catalog;
    return withFacetCounts(catalog, activeFacets).filter((e) => e.kind === 'title' || e.count > 0);
  }, [catalog, activeFacets, committed]);

  const at = useMemo(() => activeAtQuery(draft), [draft]);
  const groups = useMemo(
    () => (at || draft.tailText.trim() === '' ? [] : groupSuggestions(liveCatalog, draft.tailText)),
    [at, liveCatalog, draft.tailText],
  );
  const atKinds = useMemo(() => (at && !at.kind ? matchingAtKinds(at.rawKind) : []), [at]);
  const atItems = useMemo(() => {
    if (!at?.kind) return [];
    return filterEntries(liveCatalog, at.filter, at.kind).slice(0, 12);
  }, [at, liveCatalog]);
  const kindCounts = useMemo(() => {
    const counts = new Map<AtKind, number>();
    for (const e of liveCatalog) {
      if (e.kind === 'title' || e.count <= 0) continue;
      if (e.kind === 'work') {
        counts.set('work', (counts.get('work') ?? 0) + 1);
        continue;
      }
      counts.set(e.kind, (counts.get(e.kind) ?? 0) + 1);
    }
    return counts;
  }, [liveCatalog]);

  const showGroups = open && !at && draft.tailText.trim() !== '' && groups.length > 0;
  const showAtKinds = open && !!at && !at.kind && atKinds.length > 0;
  const showAtItems = open && !!at?.kind;
  const showAtNav = showAtKinds || showAtItems;
  const panelOpen = showGroups || showAtKinds || showAtItems;
  const canBack = !!at && (!!at.kind || at.before.length > 0 || at.rawKind.length > 0);
  const canForward = !!at && !at.kind && forwardKind !== null && matchingAtKinds(at.rawKind).includes(forwardKind);
  const showClear = !empty || committed !== null;

  type FlatItem =
    | { key: string; label: string; mode: 'entry'; entry: CatalogEntry }
    | { key: string; label: string; mode: 'atKind'; atKind: AtKind };
  const flat: FlatItem[] = [];
  if (showAtKinds) {
    for (const k of atKinds) flat.push({ key: `k-${k}`, label: KIND_LABEL[k], mode: 'atKind', atKind: k });
  } else if (showAtItems) {
    for (const item of atItems) flat.push({ key: `a-${item.kind}-${item.key}`, label: item.label, mode: 'entry', entry: item });
  } else if (showGroups) {
    for (const g of groups) {
      for (const item of g.items) {
        flat.push({ key: `g-${g.id}-${item.key}`, label: item.label, mode: 'entry', entry: item });
      }
    }
  }

  function pauseDemoForEdit() {
    setDemoPaused(true);
    setDemoVisible([]);
  }

  function applyEntry(entry: CatalogEntry) {
    pauseDemoForEdit();
    const pick = pickAction(entry);
    if (pick.action === 'token') {
      // Free-text panel: drop the typed needle so Enter does not AND leftover text with the mention.
      // @ drill: insertMention already keeps only the text before `@`.
      onDraftChange(insertMention(at ? draft : { ...draft, tailText: '' }, pick.token));
    } else {
      // Title-word pick replaces the whole tail (needle), never appends (`offic` + Officer).
      const label = pick.text.trim();
      const next = label ? `${label} ` : '';
      onDraftChange(setTailText(at ? { ...draft, tailText: at.before } : draft, at ? `${at.before}${next}` : next));
    }
    setOpen(true);
    setForwardKind(null);
    areaRef.current?.focus();
  }

  function enterKind(kind: AtKind) {
    if (!at) return;
    pauseDemoForEdit();
    setForwardKind(null);
    onDraftChange(setTailText(draft, `${at.before}@${kind} `));
  }

  function goBack() {
    if (!at) return;
    if (at.kind) {
      setForwardKind(at.kind);
      onDraftChange(setTailText(draft, `${at.before}@`));
      return;
    }
    setForwardKind(null);
    onDraftChange(setTailText(draft, at.before));
  }

  function goForward() {
    if (!at || at.kind || !forwardKind) return;
    onDraftChange(setTailText(draft, `${at.before}@${forwardKind} `));
    setForwardKind(null);
  }

  function runFlat(item: FlatItem) {
    if (item.mode === 'atKind') {
      enterKind(item.atKind);
      return;
    }
    applyEntry(item.entry);
  }

  function commitNow() {
    pauseDemoForEdit();
    onCommit();
    setOpen(false);
  }

  useEffect(() => {
    if (!at) setForwardKind(null);
  }, [at]);

  useEffect(() => {
    setActive(0);
  }, [draft.tailText, panelOpen]);

  useEffect(() => {
    const el = areaRef.current;
    if (!el) return;
    // Stay on the text line — never force a 36px box beside mentions.
    el.style.height = 'auto';
    const line = Math.ceil(parseFloat(getComputedStyle(el).lineHeight) || 19);
    const next = Math.min(Math.max(el.scrollHeight, line), grow === 'up' ? 100 : 140);
    el.style.height = `${next}px`;
  }, [draft.tailText, draft.segments.length, grow]);

  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', onDoc);
    return () => document.removeEventListener('mousedown', onDoc);
  }, [open]);

  // Empty + unfocused → allow demos again (click-away without typing, clear, etc.).
  useEffect(() => {
    if (empty && !focused) setDemoPaused(false);
  }, [empty, focused]);

  // Ghost typing demos when empty and idle.
  useEffect(() => {
    if (!showDemo) return;
    let cancelled = false;
    const script = DEMO_SCRIPTS[demoScript % DEMO_SCRIPTS.length] ?? [];
    let step = 0;
    setDemoVisible([]);

    const run = () => {
      if (cancelled) return;
      if (step >= script.length) {
        window.setTimeout(() => {
          if (cancelled) return;
          setDemoVisible([]);
          setDemoScript((s) => (s + 1) % DEMO_SCRIPTS.length);
        }, 2200);
        return;
      }
      const item = script[step];
      step += 1;
      if (item.kind === 'text') {
        const words = item.text.trim().split(/\s+/).filter(Boolean);
        let wi = 0;
        const tick = () => {
          if (cancelled) return;
          wi += 1;
          setDemoVisible((prev) => {
            const withoutLastText = prev.filter((p, i) => !(i === prev.length - 1 && p.kind === 'text'));
            return [...withoutLastText, { kind: 'text', text: `${words.slice(0, wi).join(' ')} ` }];
          });
          if (wi < words.length) window.setTimeout(tick, 280);
          else window.setTimeout(run, 420);
        };
        tick();
      } else {
        setDemoVisible((prev) => [...prev, item]);
        window.setTimeout(run, 520);
      }
    };
    const start = window.setTimeout(run, 400);
    return () => {
      cancelled = true;
      window.clearTimeout(start);
    };
  }, [showDemo, demoScript]);

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.nativeEvent.isComposing) return;
    if (e.key === 'Escape') {
      e.preventDefault();
      if (at?.kind) {
        goBack();
        return;
      }
      setOpen(false);
      return;
    }
    if (e.key === 'Backspace' && draft.segments.length > 0) {
      const last = draft.segments[draft.segments.length - 1];
      if (draft.tailText === '' || (/^\s+$/.test(draft.tailText) && last?.type === 'mention')) {
        e.preventDefault();
        onDraftChange(backspace(draft));
        return;
      }
    }
    // @ drill owns Enter for insert; free-text suggestions never steal Enter.
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      if ((showAtKinds || showAtItems) && flat.length > 0) {
        const item = flat[active];
        if (item) runFlat(item);
        return;
      }
      commitNow();
      return;
    }
    // Arrow selection only for @ drill — free-text rows are click/tap only.
    if (!(showAtKinds || showAtItems) || flat.length === 0) return;
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActive((i) => (i + 1) % flat.length);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActive((i) => (i - 1 + flat.length) % flat.length);
    }
  };

  const navTitle = at?.kind ? KIND_LABEL[at.kind] : at ? 'Mention' : '';

  const panel = !panelOpen ? null : (
    <div id={listId} className="aj-composer-panel aj-scroll" data-grow={grow} role="listbox" aria-label="Suggestions">
      {showAtNav && (
        <div className="aj-composer-nav">
          <button
            type="button"
            className="aj-composer-nav-btn"
            disabled={!canBack}
            aria-label="Back"
            onMouseDown={(e) => e.preventDefault()}
            onClick={goBack}
          >
            <ChevronLeft size={14} strokeWidth={2} />
          </button>
          <button
            type="button"
            className="aj-composer-nav-btn"
            disabled={!canForward}
            aria-label="Forward"
            onMouseDown={(e) => e.preventDefault()}
            onClick={goForward}
          >
            <ChevronRight size={14} strokeWidth={2} />
          </button>
          <span className="aj-composer-nav-title truncate">{navTitle}</span>
        </div>
      )}
      {showAtKinds &&
        atKinds.map((k, i) => (
          <button
            key={k}
            type="button"
            className="aj-option aj-composer-kind"
            data-active={active === i}
            role="option"
            aria-selected={active === i}
            onMouseEnter={() => setActive(i)}
            onClick={() => enterKind(k)}
          >
            <span className="min-w-0 flex-1 truncate">{KIND_LABEL[k]}</span>
            <span className="aj-faint" style={{ fontVariantNumeric: 'tabular-nums' }}>
              {kindCounts.get(k) ?? 0}
            </span>
            <ChevronRight size={14} strokeWidth={1.8} className="aj-faint shrink-0" aria-hidden />
          </button>
        ))}
      {showAtItems &&
        (atItems.length === 0 ? (
          <div className="aj-muted px-2 py-2">No matches with open roles</div>
        ) : (
          atItems.map((item, i) => (
            <SuggestRow
              key={`${item.kind}-${item.key}`}
              entry={item}
              active={active === i}
              onHover={() => setActive(i)}
              onPick={() => applyEntry(item)}
            />
          ))
        ))}
      {showGroups &&
        groups.map((g) => (
          <div key={g.id}>
            <div className="aj-option-label">{g.title}</div>
            {g.items.map((item) => (
              <SuggestRow
                key={`${g.id}-${item.key}`}
                entry={item}
                active={false}
                onHover={() => undefined}
                onPick={() => applyEntry(item)}
              />
            ))}
          </div>
        ))}
    </div>
  );

  return (
    <div ref={rootRef} className="aj-composer relative min-w-0 flex-1" data-grow={grow}>
      {grow === 'up' && panel}
      <div className="aj-composer-shell">
        <div className="aj-composer-field relative">
          <div
            className="aj-composer-surface"
            onClick={() => {
              areaRef.current?.focus();
              setOpen(true);
            }}
          >
            {draft.segments.map((seg, i) =>
              seg.type === 'mention' ? (
                <span
                  key={seg.mention.id}
                  className="aj-composer-mention"
                  aria-label={`${seg.mention.kind === 'work' ? 'Work style' : KIND_LABEL[seg.mention.kind as AtKind] ?? seg.mention.kind}: ${seg.mention.label}`}
                >
                  @{seg.mention.label}
                </span>
              ) : (
                <span key={`t-${i}-${seg.text.length}`} className="aj-composer-text-seg">
                  {seg.text}
                </span>
              ),
            )}
            {showDemo && (
              <div className="aj-composer-demo" aria-hidden>
                {demoVisible.map((step, i) =>
                  step.kind === 'text' ? (
                    <span key={`d-t-${i}`} className="aj-composer-demo-text">
                      {step.text}
                    </span>
                  ) : (
                    <span key={`d-m-${i}`} className="aj-composer-mention aj-composer-mention-demo">
                      @{step.mention.label}
                    </span>
                  ),
                )}
              </div>
            )}
            <textarea
              ref={areaRef}
              className="aj-composer-input"
              rows={1}
              enterKeyHint="search"
              placeholder={
                empty && !showDemo
                  ? committed
                    ? 'Add @ or type more…'
                    : placeholder
                  : empty && showDemo
                    ? ''
                    : !empty
                      ? ''
                      : placeholder
              }
              value={draft.tailText}
              onChange={(e) => {
                pauseDemoForEdit();
                onDraftChange(setTailText(draft, e.target.value));
                setOpen(true);
              }}
              onFocus={() => {
                setFocused(true);
                setOpen(true);
              }}
              onBlur={() => {
                setFocused(false);
                // Click away with an empty field: demos return.
                if (draft.segments.length === 0 && draft.tailText.trim() === '') {
                  setDemoPaused(false);
                }
              }}
              onKeyDown={onKeyDown}
              aria-label="Search with AI"
              aria-expanded={panelOpen}
              aria-controls={panelOpen ? listId : undefined}
              aria-autocomplete="list"
            />
          </div>
          <div className="aj-composer-actions">
            {showClear && (
              <button
                type="button"
                className="aj-composer-action"
                onClick={() => {
                  onClear();
                  setDemoPaused(false);
                  areaRef.current?.focus();
                  setOpen(true);
                }}
                aria-label="Clear search"
              >
                <X size={14} />
              </button>
            )}
            <button
              type="button"
              className="aj-composer-submit-btn"
              onClick={commitNow}
              aria-label="Search"
              title="Search"
            >
              <ArrowRight size={15} strokeWidth={2.25} aria-hidden />
            </button>
          </div>
        </div>
        {dirty && (
          <div className="aj-composer-dirty">
            {showAtKinds || showAtItems ? 'Enter to add · Search when ready' : 'Enter to search'}
          </div>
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
      <span className="min-w-0 flex-1 truncate">{entry.label}</span>
      <span className="aj-faint" style={{ fontVariantNumeric: 'tabular-nums' }}>
        {entry.count}
      </span>
    </button>
  );
}

export { emptyDraft };
