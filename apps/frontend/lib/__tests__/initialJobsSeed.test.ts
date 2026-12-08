/** @jest-environment jsdom */

import {
  INITIAL_JOBS_SCRIPT_ID,
  INITIAL_JOBS_WINDOW_KEY,
  jsonForScriptTag,
  readInitialJobsFromDom,
  type InitialJobsSeed,
} from '../site/initialJobsSeed';

describe('jsonForScriptTag', () => {
  it('escapes characters that could break out of a script body', () => {
    const payload = {
      title: '</script><img onerror=alert(1)>',
      amp: 'a&b',
      line: 'a\u2028b\u2029c',
    };
    const embedded = jsonForScriptTag(payload);
    expect(embedded).not.toContain('</script>');
    expect(embedded).toContain('\\u003c/script\\u003e');
    expect(embedded).toContain('\\u0026');
    expect(JSON.parse(embedded)).toEqual(payload);
  });
});

describe('readInitialJobsFromDom', () => {
  beforeEach(() => {
    document.body.innerHTML = '';
    delete window[INITIAL_JOBS_WINDOW_KEY];
  });

  it('returns null when the seed element is missing', () => {
    expect(readInitialJobsFromDom()).toBeNull();
  });

  it('parses the UX-11 discovery seed object', () => {
    const seed: InitialJobsSeed = {
      jobs: [{ id: 'a', title: 'Officer', org: 'UNICEF', location: null, country_iso: null, apply_url: 'https://x', deadline: null }],
      total: 2054,
      open_count: 2054,
      facets: { org: { UNICEF: 12 } },
    };
    const script = document.createElement('script');
    script.id = INITIAL_JOBS_SCRIPT_ID;
    script.type = 'application/json';
    script.textContent = jsonForScriptTag(seed);
    document.body.appendChild(script);
    expect(readInitialJobsFromDom()).toEqual(seed);
  });

  it('accepts a legacy bare job array', () => {
    const jobs = [{ id: 'a', title: 'Officer', org: 'UNICEF', location: null, country_iso: null, apply_url: 'https://x', deadline: null }];
    const script = document.createElement('script');
    script.id = INITIAL_JOBS_SCRIPT_ID;
    script.type = 'application/json';
    script.textContent = jsonForScriptTag(jobs);
    document.body.appendChild(script);
    expect(readInitialJobsFromDom()).toEqual({
      jobs,
      total: 1,
      open_count: 1,
      facets: {},
    });
  });

  it('prefers the bootstrap window global when set', () => {
    const seed: InitialJobsSeed = {
      jobs: [{ id: 'b', title: 'Analyst', org: 'WFP', location: null, country_iso: null, apply_url: 'https://y', deadline: null }],
      total: 10,
      open_count: 10,
      facets: {},
    };
    window[INITIAL_JOBS_WINDOW_KEY] = seed;
    expect(readInitialJobsFromDom()).toEqual(seed);
    delete window[INITIAL_JOBS_WINDOW_KEY];
  });
});
