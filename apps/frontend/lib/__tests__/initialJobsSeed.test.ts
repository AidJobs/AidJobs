/** @jest-environment jsdom */

import {
  INITIAL_JOBS_SCRIPT_ID,
  INITIAL_JOBS_WINDOW_KEY,
  jsonForScriptTag,
  readInitialJobsFromDom,
  slimSeedFacetsForEmbed,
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

  it('keeps the seed answer time (W-1) and drops an invalid one', () => {
    const base = { jobs: [], total: 0, open_count: 0, facets: {} };
    window[INITIAL_JOBS_WINDOW_KEY] = { ...base, generated_at: 1_798_000_000_000 };
    expect(readInitialJobsFromDom()?.generated_at).toBe(1_798_000_000_000);
    window[INITIAL_JOBS_WINDOW_KEY] = { ...base, generated_at: 'yesterday' } as unknown as InitialJobsSeed;
    expect(readInitialJobsFromDom()).toEqual(base);
    delete window[INITIAL_JOBS_WINDOW_KEY];
  });
});

describe('slimSeedFacetsForEmbed', () => {
  it('omits the title facet and keeps other facet maps', () => {
    const facets = {
      title: { Officer: 3 },
      org: { UNICEF: 12 },
      country: { Kenya: 4 },
      sector: { Health: 2 },
      role: { Officer: 1 },
      function: { Programme: 1 },
      hub: { Nairobi: 1 },
      contract: { Fixed: 1 },
      work: { Remote: 1 },
      deadline: { soon: 5 },
      day: { '2026-12-09': 2 },
    };
    const slim = slimSeedFacetsForEmbed(facets);
    expect(slim.title).toBeUndefined();
    expect(slim.org).toEqual({ UNICEF: 12 });
    expect(slim.country).toEqual({ Kenya: 4 });
    expect(slim.sector).toEqual({ Health: 2 });
    expect(slim.role).toEqual({ Officer: 1 });
    expect(slim.function).toEqual({ Programme: 1 });
    expect(slim.hub).toEqual({ Nairobi: 1 });
    expect(slim.contract).toEqual({ Fixed: 1 });
    expect(slim.work).toEqual({ Remote: 1 });
    expect(slim.deadline).toEqual({ soon: 5 });
    expect(slim.day).toEqual({ '2026-12-09': 2 });
    // Original unchanged
    expect(facets.title).toEqual({ Officer: 3 });
  });
});
