import type { RawJob } from './jobs';

/** Inline JSON seed on the homepage (UX-17 Phase 2). */
export const INITIAL_JOBS_SCRIPT_ID = 'aidjobs-initial-jobs';

/** Optional bootstrap global set by `InitialJobsScript` before client bundle runs. */
export const INITIAL_JOBS_WINDOW_KEY = '__AIDJOBS_INITIAL_JOBS__';

declare global {
  interface Window {
    [INITIAL_JOBS_WINDOW_KEY]?: RawJob[];
  }
}

/** Server-rendered job rows kept for crawlers until the client list hydrates. */
export const INITIAL_JOBS_SEO_LIST_ID = 'aidjobs-initial-jobs-seo';

/** Escape JSON embedded in a `<script type="application/json">` body. */
export function jsonForScriptTag(value: unknown): string {
  return JSON.stringify(value)
    .replace(/</g, '\\u003c')
    .replace(/>/g, '\\u003e')
    .replace(/&/g, '\\u0026')
    .replace(/\u2028/g, '\\u2028')
    .replace(/\u2029/g, '\\u2029');
}

/** Read the homepage seed after parse; safe when the element is missing or invalid. */
export function readInitialJobsFromDom(): RawJob[] | null {
  if (typeof window !== 'undefined') {
    const fromWin = window[INITIAL_JOBS_WINDOW_KEY];
    if (Array.isArray(fromWin)) return fromWin;
  }
  if (typeof document === 'undefined') return null;
  const el = document.getElementById(INITIAL_JOBS_SCRIPT_ID);
  if (!el?.textContent) return null;
  try {
    const parsed: unknown = JSON.parse(el.textContent);
    if (!Array.isArray(parsed)) return null;
    return parsed as RawJob[];
  } catch {
    return null;
  }
}