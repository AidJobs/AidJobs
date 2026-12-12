/** @jest-environment node */

import fs from 'fs';
import path from 'path';
import { canLoadMore, isClosingPending, listIsStale } from '../site/discoveryListState';

const root = path.join(__dirname, '..', '..');
const A = '{"q":"kenya"}';
const B = '{"q":"wash"}';

describe('stale rows while a replacement search loads', () => {
  it('does not mark rows stale when they answer the current query', () => {
    expect(listIsStale({ listKey: A, queryKey: A, savedOnly: false, load: 'ready' })).toBe(false);
  });

  it('marks rows stale when the query changed and the new search has not settled', () => {
    expect(listIsStale({ listKey: A, queryKey: B, savedOnly: false, load: 'loading' })).toBe(true);
    // The frame before the fetch effect flips load to loading must not look settled either.
    expect(listIsStale({ listKey: A, queryKey: B, savedOnly: false, load: 'ready' })).toBe(true);
  });

  it('is not stale when no rows are held, after a failure, or in Saved', () => {
    expect(listIsStale({ listKey: null, queryKey: B, savedOnly: false, load: 'loading' })).toBe(false);
    expect(listIsStale({ listKey: A, queryKey: B, savedOnly: false, load: 'failed' })).toBe(false);
    expect(listIsStale({ listKey: A, queryKey: B, savedOnly: true, load: 'loading' })).toBe(false);
  });

  it('refuses paging while rows are stale or a replacement is loading', () => {
    const base = {
      savedOnly: false,
      loadingMore: false,
      load: 'ready' as const,
      listStale: false,
      listLength: 25,
      matchTotal: 80,
    };
    expect(canLoadMore(base)).toBe(true);
    expect(canLoadMore({ ...base, listStale: true })).toBe(false);
    expect(canLoadMore({ ...base, load: 'loading' })).toBe(false);
    expect(canLoadMore({ ...base, loadingMore: true })).toBe(false);
    expect(canLoadMore({ ...base, savedOnly: true })).toBe(false);
    expect(canLoadMore({ ...base, listLength: 80 })).toBe(false);
  });

  it('treats Closing as pending only after a first settle, until this query arrives or fails', () => {
    const base = {
      savedOnly: false,
      closingEverSettled: true,
      closingMetaReady: false,
      closingMetaFailed: false,
    };
    expect(isClosingPending(base)).toBe(true);
    expect(isClosingPending({ ...base, closingEverSettled: false })).toBe(false);
    expect(isClosingPending({ ...base, closingMetaReady: true })).toBe(false);
    expect(isClosingPending({ ...base, closingMetaFailed: true })).toBe(false);
    expect(isClosingPending({ ...base, savedOnly: true })).toBe(false);
  });

  it('wires the hook and the page to those rules', () => {
    const hook = fs.readFileSync(path.join(root, 'lib/site/useDiscoveryList.ts'), 'utf8');
    expect(hook).toContain('listIsStale(');
    expect(hook).toContain('canLoadMore(');
    expect(hook).toContain("mode === 'append' && listKeyRef.current !== forKey");
    expect(hook).toContain('setListKey(forKey)');
    expect(hook).toContain('setClosingMetaFailedKey');
    // Rows are kept for the warming retry, not cleared on a query change.
    expect(hook).toContain('if (!hasItemsRef.current)');
    const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');
    expect(site).toContain('Updating results');
    expect(site).toContain('listStale');
    expect(site).toContain('closingPending');
  });
});