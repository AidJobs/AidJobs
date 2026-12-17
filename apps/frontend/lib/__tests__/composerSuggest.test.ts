import {
  addToken,
  buildCatalog,
  filterEntries,
  groupSuggestions,
  hubMembership,
  jobMatchesTokens,
  matchingAtKinds,
  parseAtQuery,
  pickAction,
  pickStarters,
  removeToken,
  titleWords,
  type ComposerJob,
  type ComposerToken,
} from '../site/composerSuggest';

function job(partial: Partial<ComposerJob> & Pick<ComposerJob, 'id' | 'title' | 'org'>): ComposerJob {
  return {
    iso: null,
    org_type: null,
    facts: { sectors: [], functions: [], roles: [], sector_primary: [] },
    ...partial,
  };
}

describe('parseAtQuery', () => {
  it('returns null when there is no trailing @ token', () => {
    expect(parseAtQuery('unicef')).toBeNull();
    expect(parseAtQuery('email @ mid')).toBeNull();
  });

  it('parses bare @ and partial kinds', () => {
    expect(parseAtQuery('@')).toEqual({ kind: null, rawKind: '', filter: '', before: '' });
    expect(parseAtQuery('find @or')).toEqual({ kind: null, rawKind: 'or', filter: '', before: 'find ' });
  });

  it('parses complete kinds with optional filter text', () => {
    expect(parseAtQuery('@org')).toEqual({ kind: 'org', rawKind: 'org', filter: '', before: '' });
    expect(parseAtQuery('x @country ken')).toEqual({
      kind: 'country',
      rawKind: 'country',
      filter: 'ken',
      before: 'x ',
    });
    expect(parseAtQuery('@contract Intern')).toEqual({
      kind: 'contract',
      rawKind: 'contract',
      filter: 'Intern',
      before: '',
    });
  });
});

describe('hubMembership', () => {
  it('maps un org_type and humanitarian text', () => {
    const hubs = hubMembership(
      job({
        id: '1',
        title: 'Emergency response officer',
        org: 'UNICEF',
        iso: 'US',
        org_type: 'un',
        facts: { sectors: ['Humanitarian'], functions: [], roles: [], sector_primary: [] },
      }),
    );
    expect(hubs).toEqual(expect.arrayContaining(['un', 'humanitarian']));
    expect(hubs).not.toContain('nonprofit');
  });

  it('adds nonprofit only for US-domestic EIN-verified roles', () => {
    const us = hubMembership(
      job({
        id: '1',
        title: 'Program Manager',
        org: 'Nature Conservancy',
        iso: 'US',
        org_type: 'ingo',
        ein_verified: true,
        facts: { sectors: ['Environment'], functions: [], roles: [], sector_primary: [] },
      }),
    );
    expect(us).toContain('nonprofit');
    const unverified = hubMembership(
      job({
        id: '1b',
        title: 'Program Manager',
        org: 'Nature Conservancy',
        iso: 'US',
        org_type: 'ingo',
        facts: { sectors: ['Environment'], functions: [], roles: [], sector_primary: [] },
      }),
    );
    expect(unverified).not.toContain('nonprofit');
    expect(unverified).toContain('ngo');
    const overseas = hubMembership(
      job({
        id: '2',
        title: 'Education Specialist',
        org: 'Plan International',
        iso: 'KE',
        org_type: 'ingo',
        ein_verified: true,
        facts: { sectors: ['Education'], functions: [], roles: [], sector_primary: [] },
      }),
    );
    expect(overseas).not.toContain('nonprofit');
    expect(overseas).toContain('ngo');
  });
});

describe('buildCatalog + empty-count exclusion', () => {
  const jobs: ComposerJob[] = [
    job({
      id: '1',
      title: 'Finance Officer Kenya',
      org: 'UNICEF',
      iso: 'KE',
      org_type: 'un',
      facts: {
        contract: 'Internship',
        sectors: ['Health'],
        functions: ['Finance'],
        roles: ['Finance, Accounting & Audit'],
        sector_primary: [{ browse: 'Health' }],
      },
    }),
    job({
      id: '2',
      title: 'Finance Analyst',
      org: 'UNICEF',
      iso: 'KE',
      org_type: 'un',
      facts: {
        sectors: ['Health'],
        functions: ['Finance'],
        roles: ['Finance, Accounting & Audit'],
        sector_primary: [{ browse: 'Health' }],
      },
    }),
    job({
      id: '3',
      title: 'WASH Coordinator',
      org: 'Oxfam',
      iso: 'UG',
      org_type: 'ingo',
      facts: {
        sectors: ['WASH & water'],
        functions: ['Programmes'],
        roles: [],
        sector_primary: [{ browse: 'WASH & water' }],
      },
    }),
  ];

  it('builds counts and omits zero-count entries', () => {
    const catalog = buildCatalog(jobs);
    expect(catalog.every((e) => e.count > 0)).toBe(true);
    const unicef = catalog.find((e) => e.kind === 'org' && e.key === 'UNICEF');
    expect(unicef?.count).toBe(2);
    expect(unicef?.href).toMatch(/^\/org\//);
    const ke = catalog.find((e) => e.kind === 'country' && e.key === 'KE');
    expect(ke?.count).toBe(2);
    expect(catalog.find((e) => e.kind === 'hub' && e.key === 'un')?.count).toBe(2);
    expect(catalog.find((e) => e.kind === 'contract' && e.key === 'Internship')?.count).toBe(1);
  });

  it('groups typed suggestions and skips empty groups', () => {
    const catalog = buildCatalog(jobs);
    const groups = groupSuggestions(catalog, 'fin');
    expect(groups.map((g) => g.id)).toEqual(expect.arrayContaining(['role', 'function', 'title']));
    expect(groups.every((g) => g.items.length > 0)).toBe(true);
    expect(groupSuggestions(catalog, 'zzzzz')).toEqual([]);
  });

  it('filters @ picker lists and excludes empty counts', () => {
    const catalog = buildCatalog(jobs);
    const orgs = filterEntries(catalog, 'uni', 'org');
    expect(orgs.map((e) => e.key)).toEqual(['UNICEF']);
    expect(filterEntries(catalog, '', 'org').every((e) => e.count > 0)).toBe(true);
    expect(filterEntries(catalog, 'intern', 'contract').map((e) => e.key)).toEqual(['Internship']);
  });
});

describe('pickStarters', () => {
  it('returns only live-count starters and at most four', () => {
    const catalog = buildCatalog([
      job({ id: '1', title: 'Officer', org: 'UNICEF', iso: 'KE', org_type: 'un', facts: { sectors: ['Health'], functions: [], roles: ['HR, Admin & Ops'], sector_primary: [] } }),
      job({ id: '2', title: 'Advisor', org: 'Oxfam', iso: 'UG', org_type: 'ingo', facts: { sectors: ['Education'], functions: [], roles: [], sector_primary: [] } }),
    ]);
    const starters = pickStarters(catalog, 4);
    expect(starters.length).toBeGreaterThanOrEqual(3);
    expect(starters.length).toBeLessThanOrEqual(4);
    expect(starters.every((s) => s.count > 0)).toBe(true);
    expect(starters.some((s) => s.kind === 'work')).toBe(true);
  });

  it('returns fewer than three when the catalog is thin rather than inventing', () => {
    const catalog = buildCatalog([job({ id: '1', title: 'A', org: 'OnlyOrg', iso: null })]);
    const starters = pickStarters(catalog, 0);
    expect(starters.length).toBeGreaterThanOrEqual(1);
    expect(starters.every((s) => s.count > 0)).toBe(true);
  });
});

describe('pickAction + matchingAtKinds + titleWords', () => {
  it('maps picks to tokens (no navigate) or free-text query', () => {
    expect(pickAction({ kind: 'org', key: 'UNICEF', label: 'UNICEF', count: 2, href: '/org/unicef' })).toEqual({
      action: 'token',
      token: { kind: 'org', key: 'UNICEF', label: 'UNICEF' },
    });
    expect(pickAction({ kind: 'hub', key: 'un', label: 'UN', count: 2, href: '/hubs/un' })).toEqual({
      action: 'token',
      token: { kind: 'hub', key: 'un', label: 'UN' },
    });
    expect(pickAction({ kind: 'contract', key: 'Internship', label: 'Internships', count: 1 })).toEqual({
      action: 'token',
      token: { kind: 'contract', key: 'Internship', label: 'Internships' },
    });
    expect(pickAction({ kind: 'title', key: 'finance', label: 'Finance', count: 3 })).toEqual({
      action: 'query',
      text: 'Finance',
    });
    expect(pickAction({ kind: 'work', key: 'Remote', label: 'Remote', count: 1 })).toEqual({
      action: 'token',
      token: { kind: 'work', key: 'Remote', label: 'Remote' },
    });
  });

  it('matches partial @ kinds including contract', () => {
    expect(matchingAtKinds('')).toContain('org');
    expect(matchingAtKinds('')).toContain('contract');
    expect(matchingAtKinds('')).toContain('work');
    expect(matchingAtKinds('or')).toEqual(['org']);
    expect(matchingAtKinds('sec')).toEqual(['sector']);
    expect(matchingAtKinds('con')).toEqual(['contract']);
    expect(matchingAtKinds('wo')).toEqual(['work']);
  });

  it('drops stopwords from titles', () => {
    expect(titleWords('Officer for the Programme')).toEqual(expect.arrayContaining(['Officer', 'Programme']));
    expect(titleWords('Officer for the Programme').map((w) => w.toLowerCase())).not.toContain('for');
  });
});

describe('addToken / removeToken / jobMatchesTokens', () => {
  const unicef: ComposerToken = { kind: 'org', key: 'UNICEF', label: 'UNICEF' };
  const oxfam: ComposerToken = { kind: 'org', key: 'Oxfam', label: 'Oxfam' };
  const role: ComposerToken = {
    kind: 'role',
    key: 'Programme management',
    label: 'Programme management',
  };
  const intern: ComposerToken = { kind: 'contract', key: 'Internship', label: 'Internships' };

  const jobs: ComposerJob[] = [
    job({
      id: '1',
      title: 'Programme Manager',
      org: 'UNICEF',
      org_type: 'un',
      facts: { contract: 'Internship', roles: ['Programme management'], functions: [], sectors: [], sector_primary: [] },
    }),
    job({
      id: '2',
      title: 'Advisor',
      org: 'UNICEF',
      org_type: 'un',
      facts: { contract: 'Staff', roles: ['Programme management'], functions: [], sectors: [], sector_primary: [] },
    }),
    job({
      id: '3',
      title: 'Intern',
      org: 'Oxfam',
      org_type: 'ingo',
      facts: { contract: 'Internship', roles: ['Logistics'], functions: [], sectors: [], sector_primary: [] },
    }),
  ];

  it('dedupes by kind+key and moves refreshed token to the end', () => {
    expect(addToken([unicef, role], unicef)).toEqual([role, unicef]);
    expect(addToken([unicef], oxfam)).toEqual([unicef, oxfam]);
  });

  it('removes a single token', () => {
    expect(removeToken([unicef, role, intern], 'role', 'Programme management')).toEqual([unicef, intern]);
  });

  it('ANDs across kinds and ORs within a kind', () => {
    expect(jobs.filter((j) => jobMatchesTokens(j, [unicef, role, intern])).map((j) => j.id)).toEqual(['1']);
    expect(jobs.filter((j) => jobMatchesTokens(j, [unicef, oxfam])).map((j) => j.id).sort()).toEqual(['1', '2', '3']);
    expect(jobs.filter((j) => jobMatchesTokens(j, [role, intern])).map((j) => j.id)).toEqual(['1']);
    expect(jobMatchesTokens(jobs[0], [])).toBe(true);
  });
});
