/**
 * @jest-environment jsdom
 *
 * W-1: the home list skips its first-paint refresh while the server seed is under 10 minutes old.
 */
import { act, createElement, useEffect } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import type { InitialJobsSeed } from '../site/initialJobsSeed';
import {
  useDiscoveryList,
  type DiscoveryListQuery,
  type DiscoveryListState,
} from '../site/useDiscoveryList';
import { SEED_FRESH_MS } from '../site/discoveryListState';

jest.mock('../site/scheduleIdle', () => ({
  scheduleIdle: (cb: () => void) => {
    cb();
    return () => undefined;
  },
}));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

/** Midday UTC, so the visitor's local day equals the UTC day in every zone from UTC-11 to UTC+11. */
const NOW = Date.UTC(2026, 11, 27, 12, 0, 0);
const DAY_MS = 24 * 3600_000;
const FULL_FACETS = {
  org: { 'Example Nonprofit': 3 },
  title: { Protection: 5 },
  day: {},
  deadline: { soon: 0 },
};

const UNFILTERED: DiscoveryListQuery = {
  sort: 'recommended',
  q: '',
  orgs: [],
  countries: [],
  deadlines: [],
  sectors: [],
  contract: [],
  level: [],
  openTo: [],
  work: [],
  language: [],
  day: null,
  mentions: [],
  savedOnly: false,
};

function seed(generatedAt?: number, facets: InitialJobsSeed['facets'] = { org: { 'Example Nonprofit': 3 } }) {
  const value: InitialJobsSeed = {
    jobs: [
      {
        id: '11111111-1111-4111-8111-111111111111',
        title: 'Program Officer',
        org: 'Example Nonprofit',
        location: 'Washington, DC',
        country_iso: 'US',
        apply_url: 'https://example.org/apply',
        deadline: '2027-06-01',
      },
    ],
    total: 3,
    open_count: 3,
    facets,
  };
  if (generatedAt !== undefined) value.generated_at = generatedAt;
  return value;
}

const fetchMock = jest.fn();
let root: Root | null = null;
let container: HTMLDivElement | null = null;
let latest: DiscoveryListState | null = null;

function Probe(props: {
  initialSeed: InitialJobsSeed;
  query: DiscoveryListQuery;
  todayMs: number;
  onState: (state: DiscoveryListState) => void;
}) {
  const { onState } = props;
  const state = useDiscoveryList({
    hasInitialJobs: true,
    bootPending: false,
    initialOpenCount: 3,
    initialSeed: props.initialSeed,
    query: props.query,
    todayMs: props.todayMs,
  });
  useEffect(() => onState(state), [onState, state]);
  return null;
}

async function mount(
  initialSeed: InitialJobsSeed,
  query: DiscoveryListQuery = UNFILTERED,
  todayMs: number = NOW,
) {
  container = document.createElement('div');
  root = createRoot(container);
  await act(async () => {
    root!.render(
      createElement(Probe, {
        initialSeed,
        query,
        todayMs,
        onState: (state: DiscoveryListState) => {
          latest = state;
        },
      }),
    );
  });
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

function requests() {
  return fetchMock.mock.calls.map(([url]) => new URL(String(url), 'https://www.aidjobs.co').searchParams);
}

/** The first-paint list refresh: one page of 100 for the recommended (non-Closing) list. */
function listRefreshes() {
  return requests().filter((p) => p.get('sort') === 'recommended' && p.get('size') === '100');
}

/** The composer catalogue: one job plus facets, unfiltered. */
function catalogueLoads() {
  return requests().filter((p) => p.get('sort') === 'recommended' && p.get('size') === '1');
}

beforeEach(() => {
  jest.spyOn(Date, 'now').mockReturnValue(NOW);
  fetchMock.mockReset();
  fetchMock.mockImplementation(async () => ({
    ok: true,
    status: 200,
    headers: { get: () => null },
    json: async () => ({
      status: 'ok',
      data: { items: [], total: 3, page: 1, size: 1, source: 'index', facets: FULL_FACETS, open_count: 3 },
    }),
  }));
  (globalThis as { fetch?: unknown }).fetch = fetchMock;
  latest = null;
});

afterEach(async () => {
  await act(async () => root?.unmount());
  root = null;
  container = null;
  jest.restoreAllMocks();
});

describe('home first-paint refresh (W-1)', () => {
  it('skips the list refresh for a seed under 10 minutes old and loads only the catalogue', async () => {
    await mount(seed(NOW - 5 * 60_000));
    expect(listRefreshes()).toHaveLength(0);
    expect(catalogueLoads()).toHaveLength(1);
    const catalogue = catalogueLoads()[0];
    expect(catalogue.get('facets')).toBe('true');
    expect(catalogue.get('q')).toBeNull();
    // The seed rows stay; title words from the full facets reach the composer.
    expect(latest?.listJobs).toHaveLength(1);
    expect(latest?.load).toBe('ready');
    expect(latest?.catalog.some((e) => e.kind === 'title' && e.label === 'Protection')).toBe(true);
  });

  it.each([
    ['ahead of', NOW + DAY_MS],
    ['behind', NOW - DAY_MS],
  ])('runs the refresh when the visitor day is %s the seed UTC day, even with a fresh seed', async (_case, todayMs) => {
    await mount(seed(NOW - 60_000), UNFILTERED, todayMs);
    expect(listRefreshes()).toHaveLength(1);
    expect(catalogueLoads()).toHaveLength(0);
  });

  it('aborts the catalogue request when the page unmounts', async () => {
    const signals: AbortSignal[] = [];
    fetchMock.mockImplementation((_url: string, init: RequestInit) => {
      if (init.signal) signals.push(init.signal);
      return new Promise(() => undefined);
    });
    await mount(seed(NOW - 60_000));
    expect(catalogueLoads()).toHaveLength(1);
    const catalogueSignal = signals[fetchMock.mock.calls.findIndex(([url]) => /size=1&.*sort=recommended/.test(String(url)))];
    expect(catalogueSignal.aborted).toBe(false);
    await act(async () => root?.unmount());
    root = null;
    expect(catalogueSignal.aborted).toBe(true);
  });

  it.each([
    ['exactly 10 minutes old', NOW - SEED_FRESH_MS],
    ['over 10 minutes old', NOW - SEED_FRESH_MS - 60_000],
    ['undated', undefined],
  ])('runs the list refresh as before when the seed is %s', async (_case, generatedAt) => {
    await mount(seed(generatedAt));
    expect(listRefreshes()).toHaveLength(1);
    expect(catalogueLoads()).toHaveLength(0);
  });

  it('runs the refresh when the mount query is filtered, even with a fresh seed', async () => {
    await mount(seed(NOW - 60_000), { ...UNFILTERED, countries: ['US'] });
    const refreshes = listRefreshes();
    expect(refreshes).toHaveLength(1);
    expect(refreshes[0].getAll('country')).toEqual(['US']);
  });
});
