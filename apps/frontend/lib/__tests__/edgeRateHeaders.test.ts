/**
 * @jest-environment node
 */
import {
  CLIENT_IP_HEADER,
  EDGE_KEY_HEADER,
  clientIpFromRequest,
  edgeRateHeadersSync,
  parseSingleClientIp,
  resolveVisitorClientIp,
  visitorIpFromHeaders,
} from '../site/edgeRateHeaders';

const incomingHeaders = jest.fn();
jest.mock('next/headers', () => ({ headers: () => incomingHeaders() }));

describe('parseSingleClientIp', () => {
  it('accepts one IPv4 or IPv6', () => {
    expect(parseSingleClientIp('203.0.113.10')).toBe('203.0.113.10');
    expect(parseSingleClientIp('2001:db8::1')).toBe('2001:db8::1');
    expect(parseSingleClientIp('[2001:db8::2]')).toBe('2001:db8::2');
  });

  it('rejects lists and junk', () => {
    expect(parseSingleClientIp('')).toBeNull();
    expect(parseSingleClientIp('203.0.113.10, 198.51.100.1')).toBeNull();
    expect(parseSingleClientIp('not-an-ip')).toBeNull();
    expect(parseSingleClientIp('999.1.1.1')).toBeNull();
  });
});

describe('edgeRateHeadersSync', () => {
  const ENV_NAME = 'AIDJOBS_EDGE_RATE_SECRET';
  const PLACEHOLDER = 't6-04-frontend-test-edge-secret';

  afterEach(() => {
    delete process.env[ENV_NAME];
  });

  it('attaches edge key and client IP when secret is set', () => {
    process.env[ENV_NAME] = PLACEHOLDER;
    const headers = edgeRateHeadersSync({ accept: 'application/json' }, '203.0.113.10');
    expect(headers.get(EDGE_KEY_HEADER)).toBe(PLACEHOLDER);
    expect(headers.get(CLIENT_IP_HEADER)).toBe('203.0.113.10');
    expect(headers.get('accept')).toBe('application/json');
  });

  it('omits client IP when missing or invalid', () => {
    process.env[ENV_NAME] = PLACEHOLDER;
    const headers = edgeRateHeadersSync({}, '203.0.113.10, spoofed');
    expect(headers.get(EDGE_KEY_HEADER)).toBe(PLACEHOLDER);
    expect(headers.get(CLIENT_IP_HEADER)).toBeNull();
  });

  it('sends no edge headers when secret is unset', () => {
    delete process.env[ENV_NAME];
    const headers = edgeRateHeadersSync({}, '203.0.113.10');
    expect(headers.get(EDGE_KEY_HEADER)).toBeNull();
    expect(headers.get(CLIENT_IP_HEADER)).toBeNull();
  });
});

describe('missing edge secret warning', () => {
  const ENV_NAME = 'AIDJOBS_EDGE_RATE_SECRET';
  let warn: jest.SpyInstance;

  // A fresh module each time, so the once-per-process flag starts unset.
  const freshModule = async () => {
    let mod!: typeof import('../site/edgeRateHeaders');
    await jest.isolateModulesAsync(async () => {
      mod = await import('../site/edgeRateHeaders');
    });
    return mod;
  };

  beforeEach(() => {
    warn = jest.spyOn(console, 'warn').mockImplementation(() => undefined);
  });

  afterEach(() => {
    warn.mockRestore();
    delete process.env[ENV_NAME];
  });

  it('warns once per process, naming the variable', async () => {
    delete process.env[ENV_NAME];
    const mod = await freshModule();
    mod.edgeRateHeadersSync({}, '203.0.113.10');
    await mod.edgeRateHeaders({}, { clientIp: '203.0.113.10' });
    expect(mod.edgeRateSecret()).toBeUndefined();
    expect(warn).toHaveBeenCalledTimes(1);
    expect(String(warn.mock.calls[0][0])).toContain(ENV_NAME);
  });

  it('treats a blank value as missing', async () => {
    process.env[ENV_NAME] = '   ';
    const mod = await freshModule();
    mod.edgeRateSecret();
    expect(warn).toHaveBeenCalledTimes(1);
  });

  it('does not warn when the secret is set, and never logs its value', async () => {
    process.env[ENV_NAME] = 'q1-frontend-test-edge-secret';
    const mod = await freshModule();
    mod.edgeRateHeadersSync({}, '203.0.113.10');
    await mod.edgeRateHeaders({}, { clientIp: '203.0.113.10' });
    expect(warn).not.toHaveBeenCalled();
  });
});

describe('visitorIpFromHeaders', () => {
  const VISITOR = '203.0.113.10';
  const FORGED = '198.51.100.66';
  const PROXIES = '192.0.2.1, 192.0.2.2, 192.0.2.3';
  const amplify = [{ AIDJOBS_AMPLIFY_PRODUCTION: 'true' }, { AIDJOBS_AMPLIFY_PREVIEW: 'true' }];
  const read = (headers: Record<string, string>, env: object) =>
    visitorIpFromHeaders(new Headers(headers), env as NodeJS.ProcessEnv);

  it.each(amplify)('takes the fourth entry from the end on Amplify (%o)', (env) => {
    expect(read({ 'x-forwarded-for': `${VISITOR}, ${PROXIES}` }, env)).toBe(VISITOR);
    expect(read({ 'x-forwarded-for': `2001:db8::1,${PROXIES}` }, env)).toBe('2001:db8::1');
  });

  it.each(amplify)('ignores addresses the visitor sent on Amplify (%o)', (env) => {
    const forged = `${FORGED}, 198.51.100.67, ${VISITOR}, ${PROXIES}`;
    expect(read({ 'x-forwarded-for': forged, 'x-real-ip': FORGED }, env)).toBe(VISITOR);
  });

  it.each(amplify)('returns null on Amplify when the proxy chain is short or missing (%o)', (env) => {
    expect(read({ 'x-forwarded-for': PROXIES, 'x-real-ip': FORGED }, env)).toBeNull();
    expect(read({ 'x-real-ip': FORGED }, env)).toBeNull();
  });

  it('keeps the first entry, then x-real-ip, everywhere else', () => {
    expect(read({ 'x-forwarded-for': `${VISITOR}, ${PROXIES}` }, { VERCEL: '1' })).toBe(VISITOR);
    expect(read({ 'x-real-ip': VISITOR }, {})).toBe(VISITOR);
  });

  it('is what the public proxy routes and server-rendered pages use', async () => {
    const saved = process.env.AIDJOBS_AMPLIFY_PRODUCTION;
    process.env.AIDJOBS_AMPLIFY_PRODUCTION = 'true';
    try {
      const request = new Request('https://www.aidjobs.co/api/search/query', {
        headers: { 'x-forwarded-for': `${FORGED}, ${VISITOR}, ${PROXIES}` },
      });
      expect(clientIpFromRequest(request)).toBe(VISITOR);
      incomingHeaders.mockResolvedValue(request.headers);
      expect(await resolveVisitorClientIp()).toBe(VISITOR);
    } finally {
      if (saved === undefined) delete process.env.AIDJOBS_AMPLIFY_PRODUCTION;
      else process.env.AIDJOBS_AMPLIFY_PRODUCTION = saved;
    }
  });
});
