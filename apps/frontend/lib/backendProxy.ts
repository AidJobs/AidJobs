import { NextResponse } from 'next/server';
import { adminBackendFetch, adminBackendOrigin } from './adminBackend';
import { clientIpFromRequest, edgeRateHeadersSync } from './site/edgeRateHeaders';

/**
 * One way for the proxy routes under app/api to call the backend (security plan, stage 4).
 *
 * The backend's JSON answers and status codes pass through, with its X-Request-ID. Nothing else
 * from the backend or from Node reaches the browser: a failure gets fixed text, and the log gets
 * one line with the route, the status or "unreachable", the reference, and the error's code.
 * Request and response bodies, query strings, cookies, and error messages are never logged.
 */

export const MESSAGES = {
  unavailable: 'The service did not answer. Try again shortly.',
  adminUnavailable:
    'The admin service did not answer. It may be starting up; wait a moment and try again.',
  unreadable: 'The service sent an answer that could not be read.',
  invalidRequest: 'The request was not valid.',
  invalidJson: 'The request body is not valid JSON.',
  notSignedIn: 'Authentication required',
  notFound: 'Not found',
  tooMany: 'Too many requests. Wait a moment and try again.',
} as const;

const MAX_MESSAGE_LENGTH = 300;
const REQUEST_ID = /^[0-9a-f]{32}$/;
const ERROR_CODE = /^[A-Z][A-Z0-9_]{1,39}$/;
const ERROR_NAME = /^[A-Za-z]{1,40}$/;

/** Time limit on each backend call (security stage 7 / UX-11). */
export const BACKEND_PROXY_TIMEOUT_MS = 15_000;

function timeoutSignal(ms: number): AbortSignal {
  if (typeof AbortSignal.timeout === 'function') return AbortSignal.timeout(ms);
  const controller = new AbortController();
  setTimeout(() => controller.abort(new Error('timed out')), ms);
  return controller.signal;
}

export type FailureKind = 'unavailable' | 'unreadable' | 'backend' | 'invalid-request';

/** The body of a failed answer, in the shape the route's callers already read. */
export type ErrorBody = (message: string, kind: FailureKind, requestId: string | null) => object;

/** Public status routes: `{status: 'error', error}`. The reference travels only in the header. */
export const statusErrorBody: ErrorBody = (message) => ({ status: 'error', error: message });

/** Admin routes: the message under both keys the pages read, and the reference when known. */
export const adminErrorBody: ErrorBody = (message, kind, requestId) => ({
  status: 'error',
  error: message,
  detail: message,
  ...(requestId ? { request_id: requestId } : {}),
  ...(kind === 'unavailable' ? { reason: 'unavailable' } : {}),
});

type SessionRequest = Parameters<typeof adminBackendFetch>[0];

export type ProxyCall = {
  /** The proxy's own method and path, for the log line; never a query string. */
  route: string;
  /** The backend path, query string included. */
  path: string;
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  /** Sent as JSON, labelled `application/json`. */
  body?: unknown;
  /** An admin call: the browser's session goes with it (adminBackendFetch). */
  session?: SessionRequest;
  errorBody: ErrorBody;
  /**
   * A public answer that must not be stored by the browser or a cache (admin answers never are).
   * With `sharedCaching`, it covers every answer that rule does not mark shared, errors included.
   */
  noStore?: boolean;
  /**
   * Public calls only: Cache-Control for a 2xx JSON object answer, chosen from its body; null keeps
   * the default. A shared cache gives that copy to every visitor, so the answer must not depend on
   * who asked. Errors, empty answers and admin calls never use it.
   */
  sharedCaching?: (body: object) => string | null;
  /**
   * Incoming browser request (public proxies). Used only to forward a single
   * visitor IP under the edge secret (T6-04); never logged.
   */
  incoming?: Request;
};

/** A status the browser can be given with a JSON body or none; others would make Next throw. */
function passable(status: number): boolean {
  return status >= 200 && status <= 599 && status !== 304;
}

function requestIdOf(response: Response): string | null {
  const value = response.headers.get('x-request-id');
  return value && REQUEST_ID.test(value) ? value : null;
}

function errorCode(error: unknown): string {
  const cause = (error as { cause?: { code?: unknown } } | null)?.cause;
  if (typeof cause?.code === 'string' && ERROR_CODE.test(cause.code)) return cause.code;
  const name = (error as { name?: unknown } | null)?.name;
  return typeof name === 'string' && ERROR_NAME.test(name) ? name : 'Error';
}

function logFailure(route: string, outcome: string, requestId: string | null): void {
  console.error(`[proxy] ${route}: ${outcome}${requestId ? ` (ref ${requestId.slice(0, 8)})` : ''}`);
}

/** The message for a failed backend answer: its own text when it gave one, else fixed text. */
function backendMessage(status: number, parsed: unknown): string {
  if (parsed && typeof parsed === 'object') {
    const { detail, error } = parsed as { detail?: unknown; error?: unknown };
    for (const candidate of [detail, error]) {
      if (typeof candidate === 'string' && candidate.trim()) {
        return candidate.trim().slice(0, MAX_MESSAGE_LENGTH);
      }
    }
    if (Array.isArray(detail)) return MESSAGES.invalidRequest;
  }
  if (status === 401) return MESSAGES.notSignedIn;
  if (status === 404) return MESSAGES.notFound;
  if (status === 422) return MESSAGES.invalidRequest;
  if (status === 429) return MESSAGES.tooMany;
  return `The service failed (HTTP ${status}). Try again.`;
}

const ADMIN_CACHING = 'private, no-store';

function answer(body: object | null, status: number, requestId: string | null, caching: string | null) {
  const response =
    body === null ? new NextResponse(null, { status }) : NextResponse.json(body, { status });
  if (requestId) response.headers.set('X-Request-ID', requestId);
  if (caching) response.headers.set('Cache-Control', caching);
  return response;
}

function parseJson(text: string): { ok: true; value: unknown } | { ok: false } {
  try {
    return { ok: true, value: JSON.parse(text) };
  } catch {
    return { ok: false };
  }
}

/** A `.` or `..` segment, which URL parsing would resolve into a different backend path. */
function hasDotSegment(path: string): boolean {
  return path.split(/[?#]/, 1)[0].split('/').some((segment) => segment === '.' || segment === '..');
}

export async function proxyToBackend(call: ProxyCall): Promise<NextResponse> {
  const admin = call.session !== undefined;
  const caching = admin ? ADMIN_CACHING : call.noStore ? 'no-store' : null;
  if (hasDotSegment(call.path)) {
    logFailure(call.route, 'refused, a dot segment in the path', null);
    return answer(call.errorBody(MESSAGES.invalidRequest, 'invalid-request', null), 400, null, caching);
  }
  const init: RequestInit = {
    method: call.method ?? 'GET',
    signal: timeoutSignal(BACKEND_PROXY_TIMEOUT_MS),
  };
  if (call.body !== undefined) {
    init.headers = { 'Content-Type': 'application/json' };
    init.body = JSON.stringify(call.body);
  }

  let response: Response;
  try {
    if (call.session) {
      response = await adminBackendFetch(call.session, call.path, init);
    } else {
      // Public site → API: attach edge secret (+ visitor IP when known).
      const clientIp = call.incoming ? clientIpFromRequest(call.incoming) : null;
      init.headers = edgeRateHeadersSync(init.headers, clientIp);
      response = await fetch(`${adminBackendOrigin()}${call.path}`, {
        ...init,
        cache: 'no-store',
        redirect: 'manual',
      });
    }
  } catch (error) {
    logFailure(call.route, `backend unreachable, ${errorCode(error)}`, null);
    const message = admin ? MESSAGES.adminUnavailable : MESSAGES.unavailable;
    return answer(call.errorBody(message, 'unavailable', null), 503, null, caching);
  }

  const requestId = requestIdOf(response);
  let text: string;
  try {
    text = await response.text();
  } catch (error) {
    logFailure(call.route, `answer unreadable, ${errorCode(error)}`, requestId);
    return answer(call.errorBody(MESSAGES.unreadable, 'unreadable', requestId), 502, requestId, caching);
  }

  if (!passable(response.status)) {
    logFailure(call.route, `backend ${response.status} status not passed on`, requestId);
    return answer(call.errorBody(MESSAGES.unreadable, 'unreadable', requestId), 502, requestId, caching);
  }

  if (response.ok) {
    if (response.status === 204 || response.status === 205 || text === '') {
      return answer(null, response.status, requestId, caching);
    }
    const parsed = parseJson(text);
    if (parsed.ok && parsed.value !== null && typeof parsed.value === 'object') {
      const shared = admin ? null : (call.sharedCaching?.(parsed.value) ?? null);
      return answer(parsed.value, response.status, requestId, shared ?? caching);
    }
    logFailure(call.route, `backend ${response.status} answer not JSON`, requestId);
    return answer(call.errorBody(MESSAGES.unreadable, 'unreadable', requestId), 502, requestId, caching);
  }

  const parsed = parseJson(text);
  logFailure(call.route, `backend ${response.status}`, requestId);
  const message = backendMessage(response.status, parsed.ok ? parsed.value : null);
  return answer(call.errorBody(message, 'backend', requestId), response.status, requestId, caching);
}

/** The browser's JSON body, or a 400 with fixed text when it is not JSON. */
export async function readJsonBody(
  request: Request,
  errorBody: ErrorBody,
  admin = false
): Promise<{ ok: true; value: unknown } | { ok: false; response: NextResponse }> {
  try {
    return { ok: true, value: await request.json() };
  } catch {
    return {
      ok: false,
      response: answer(
        errorBody(MESSAGES.invalidJson, 'invalid-request', null), 400, null, admin ? ADMIN_CACHING : null
      ),
    };
  }
}
