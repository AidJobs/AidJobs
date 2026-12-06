/** @jest-environment jsdom */

import {
  INITIAL_JOBS_SCRIPT_ID,
  jsonForScriptTag,
  readInitialJobsFromDom,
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
  });

  it('returns null when the seed element is missing', () => {
    expect(readInitialJobsFromDom()).toBeNull();
  });

  it('parses the homepage JSON seed', () => {
    const jobs = [{ id: 'a', title: 'Officer', org: 'UNICEF', location: null, country_iso: null, apply_url: 'https://x' }];
    const script = document.createElement('script');
    script.id = INITIAL_JOBS_SCRIPT_ID;
    script.type = 'application/json';
    script.textContent = jsonForScriptTag(jobs);
    document.body.appendChild(script);
    expect(readInitialJobsFromDom()).toEqual(jobs);
  });
});