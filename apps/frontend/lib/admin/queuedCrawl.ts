// S-5: in role web the backend queues crawl-now and enrich for the crawl program, which looks
// for queued requests every 15 seconds. The open crawl details are read again after that.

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
  /** The source whose crawl details are open, or null. Any change drops pending refreshes. */
  setOpenSource(sourceId: string | null): void;
  /** Replaces pending refreshes; true when this source's details are open and new ones are set. */
  schedule(sourceId: string): boolean;
};

export function createQueuedRefresh(refresh: (sourceId: string) => void): QueuedRefresh {
  let openSource: string | null = null;
  let timers: ReturnType<typeof setTimeout>[] = [];

  const clear = () => {
    for (const timer of timers) clearTimeout(timer);
    timers = [];
  };

  return {
    setOpenSource(sourceId) {
      if (sourceId === openSource) return;
      clear();
      openSource = sourceId;
    },
    schedule(sourceId) {
      clear();
      if (openSource !== sourceId) return false;
      timers = QUEUED_REFRESH_DELAYS_MS.map((delay) => setTimeout(() => refresh(sourceId), delay));
      return true;
    },
  };
}
