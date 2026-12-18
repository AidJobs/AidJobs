/**
 * @jest-environment node
 */
import {
  CLIENT_IP_HEADER,
  EDGE_KEY_HEADER,
  edgeRateHeadersSync,
  parseSingleClientIp,
} from '../site/edgeRateHeaders';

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
