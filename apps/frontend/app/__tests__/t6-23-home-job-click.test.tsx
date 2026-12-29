/**
 * T6-23: a home JobRow title click opens the side panel once, and Close leaves it closed.
 */
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { EMPTY_FACTS } from '@/lib/site/facts';
import type { InitialJobsSeed } from '@/lib/site/initialJobsSeed';
import { utcDay } from '@/lib/site/jobs';

jest.mock('next/navigation', () => ({
  useRouter: () => ({ push: jest.fn(), replace: jest.fn(), prefetch: jest.fn() }),
}));

jest.mock('next/dynamic', () => () => {
  const Stub = () => null;
  Stub.displayName = 'DynamicStub';
  return Stub;
});

import PublicSite from '@/components/site/PublicSite';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const ID = '11111111-1111-4111-8111-111111111111';

function seed(): InitialJobsSeed {
  return {
    jobs: [
      {
        id: ID,
        title: 'Program Officer',
        org: 'Example Nonprofit',
        location: 'Washington, DC',
        country_iso: 'US',
        is_remote: false,
        deadline: '2027-06-01',
        apply_url: 'https://example.org/apply',
        facts: { ...EMPTY_FACTS },
      },
    ],
    total: 1,
    open_count: 1,
    facets: { org: { 'Example Nonprofit': 1 } },
  };
}

describe('T6-23 home JobRow title click', () => {
  let host: HTMLDivElement;
  let root: Root;
  let now: jest.SpyInstance<number, []>;

  beforeEach(() => {
    // PublicSite reads the day from Date.now after mount; keep it before the job's deadline.
    now = jest.spyOn(Date, 'now').mockReturnValue(Date.UTC(2026, 11, 20, 12));
    Object.defineProperty(window, 'matchMedia', {
      writable: true,
      value: (query: string) => ({
        matches: false,
        media: query,
        addEventListener: jest.fn(),
        removeEventListener: jest.fn(),
        addListener: jest.fn(),
        removeListener: jest.fn(),
        dispatchEvent: jest.fn(),
      }),
    });
    global.fetch = jest.fn(async () =>
      ({
        ok: true,
        status: 200,
        json: async () => ({
          status: 'ok',
          lifecycle: 'open',
          data: {
            id: ID,
            title: 'Program Officer',
            org_name: 'Example Nonprofit',
            apply_url: 'https://example.org/apply',
            location_raw: 'Washington, DC',
            country_iso: 'US',
            is_remote: false,
            locations: ['Washington, DC'],
            deadline: '2027-06-01',
            description: 'A role.',
            facts: {},
          },
        }),
      }) as Response,
    ) as typeof fetch;
    host = document.createElement('div');
    document.body.appendChild(host);
    root = createRoot(host);
    window.history.replaceState({}, '', '/');
  });

  afterEach(() => {
    act(() => {
      root.unmount();
    });
    host.remove();
    now.mockRestore();
  });

  it('opens the panel once and Close does not reopen it', async () => {
    await act(async () => {
      root.render(
        <PublicSite
          hasInitialJobs
          openCount={1}
          serverToday={utcDay(Date.UTC(2026, 11, 20))}
          initialSeed={seed()}
        />,
      );
    });

    const title = host.querySelector(`a[href="/jobs/program-officer-${ID}"]`);
    expect(title).not.toBeNull();
    const push = jest.spyOn(window.history, 'pushState');

    await act(async () => {
      title!.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, button: 0 }));
    });

    expect(push).toHaveBeenCalledTimes(1);
    expect(window.location.search).toContain(`job=${ID}`);
    expect(host.querySelector('[aria-label="Close job"]')).not.toBeNull();

    await act(async () => {
      host.querySelector<HTMLButtonElement>('[aria-label="Close job"]')!.click();
    });
    await act(async () => {
      window.dispatchEvent(new PopStateEvent('popstate'));
    });

    expect(host.querySelector('[aria-label="Close job"]')).toBeNull();
    expect(window.location.search).not.toContain('job=');
    push.mockRestore();
  });
});
