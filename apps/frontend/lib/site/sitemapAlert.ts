/**
 * T6-06: notify the backend when the sitemap feed is ready with zero jobs.
 * Resend stays on Lightsail; the frontend never prints secrets.
 */

import { isAmplifyPreviewEnv } from './amplifyPreviewEnv';
import { edgeRateHeaders } from './edgeRateHeaders';
import { backendOrigin } from './loadJobs';

export type SitemapAlertResult = {
  delivery: string;
  http_status: number | null;
  reason?: string;
};

export type AlertSitemapOptions = {
  origin?: string;
  reason?: string;
  fetchImpl?: typeof fetch;
  timeoutMs?: number;
  env?: NodeJS.ProcessEnv;
};

/**
 * Fire-and-forget style: errors are swallowed (caller still throws for last-good).
 * Backend dedupes (~1 hour). Missing Resend env → log_only on the host.
 * T6-26: suppressed on Amplify preview only so preview never POSTs /api/sitemap/anomaly;
 * www / Vercel production alerts stay unchanged.
 */
export async function alertSitemapZeroJobs(
  options: AlertSitemapOptions = {},
): Promise<SitemapAlertResult | null> {
  const reason = (options.reason || 'ready_zero').slice(0, 200);
  if (isAmplifyPreviewEnv(options.env ?? process.env)) {
    return {
      delivery: 'suppressed_preview',
      http_status: null,
      reason,
    };
  }
  const origin = (options.origin ?? backendOrigin(options.env)).replace(/\/+$/, '');
  const fetchImpl = options.fetchImpl ?? fetch;
  const timeoutMs = options.timeoutMs ?? 10_000;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetchImpl(`${origin}/api/sitemap/anomaly`, {
      method: 'POST',
      signal: controller.signal,
      headers: await edgeRateHeaders({
        accept: 'application/json',
        'content-type': 'application/json',
      }),
      body: JSON.stringify({ reason }),
    });
    if (!res.ok) {
      console.warn(`sitemap alert: backend answered ${res.status}`);
      return null;
    }
    const body = (await res.json()) as {
      status?: unknown;
      data?: { delivery?: unknown; http_status?: unknown; reason?: unknown } | null;
    };
    if (body.status !== 'ok' || !body.data) return null;
    return {
      delivery: typeof body.data.delivery === 'string' ? body.data.delivery : 'unknown',
      http_status:
        typeof body.data.http_status === 'number' ? body.data.http_status : null,
      reason: typeof body.data.reason === 'string' ? body.data.reason : reason,
    };
  } catch (error) {
    console.warn(
      `sitemap alert: ${error instanceof Error ? error.message : String(error)}`,
    );
    return null;
  } finally {
    clearTimeout(timer);
  }
}
