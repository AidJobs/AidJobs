/**
 * Schedule work when the browser is idle, with a setTimeout fallback.
 *
 * Important: prefer `typeof window.requestIdleCallback === 'function'`.
 * An `in`-operator check against Window narrows the false branch to `never`
 * under modern `lib.dom` (the property is always declared), so
 * `window.setTimeout` fails typecheck on Vercel `next build`.
 */

export type ScheduleIdleOptions = {
  /** Passed to requestIdleCallback as its timeout (ms). */
  timeout?: number;
  /** Delay for the setTimeout fallback (ms). */
  fallbackMs?: number;
};

/** Returns a cancel function (safe to call more than once). */
export function scheduleIdle(
  cb: () => void,
  opts: ScheduleIdleOptions = {},
): () => void {
  if (typeof window === 'undefined') {
    return () => {};
  }
  const timeout = opts.timeout ?? 1500;
  const fallbackMs = opts.fallbackMs ?? 250;
  if (typeof window.requestIdleCallback === 'function') {
    const id = window.requestIdleCallback(cb, { timeout });
    return () => window.cancelIdleCallback(id);
  }
  const t = window.setTimeout(cb, fallbackMs);
  return () => window.clearTimeout(t);
}
