// S-5: in role web the backend queues crawl-now and enrich for the crawl program, which looks
// for queued requests every 15 seconds. The sources list is read again after that.

export const QUEUED_REFRESH_DELAYS_MS = [20_000, 45_000] as const;

const FALLBACK_MESSAGE = 'Queued; the crawl program runs it';

type CrawlAnswer = {
  status?: unknown;
  message?: unknown;
  data?: { queued?: unknown } | null;
};

/** The backend's message when the answer says the action was queued; null otherwise. */
export function queuedCrawlMessage(answer: unknown): string | null {
  if (!answer || typeof answer !== 'object') return null;
  const { status, message, data } = answer as CrawlAnswer;
  if (status !== 'ok' || data?.queued !== true) return null;
  return typeof message === 'string' && message.trim() ? message : FALLBACK_MESSAGE;
}

export type QueuedRefresh = {
  /** The page is mounted; refreshes may be scheduled. Safe to call again after unmount. */
  mount(refresh: () => void): void;
  /** Drops pending refreshes and refuses new ones until the next mount. */
  unmount(): void;
  /** Replaces pending refreshes; false, with nothing scheduled, while the page is unmounted. */
  schedule(): boolean;
};

export function createQueuedRefresh(): QueuedRefresh {
  let refresh: (() => void) | null = null;
  let timers: ReturnType<typeof setTimeout>[] = [];

  const clear = () => {
    for (const timer of timers) clearTimeout(timer);
    timers = [];
  };

  return {
    mount(next) {
      refresh = next;
    },
    unmount() {
      refresh = null;
      clear();
    },
    schedule() {
      clear();
      const run = refresh;
      if (!run) return false;
      timers = QUEUED_REFRESH_DELAYS_MS.map((delay) => setTimeout(run, delay));
      return true;
    },
  };
}
