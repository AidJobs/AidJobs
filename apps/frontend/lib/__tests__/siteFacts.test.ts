import {
  contractChipHint,
  CONTRACT_HINT,
  EMPTY_FACTS,
  factsOf,
  parseFacts,
  SECTOR_FILTER_HINT,
  sectorProvenanceHint,
  typicalExperience,
} from '../site/facts';

describe('parseFacts (server wire shape)', () => {
  it('returns null for missing or non-object values', () => {
    expect(parseFacts(undefined)).toBeNull();
    expect(parseFacts(null)).toBeNull();
    expect(parseFacts('Fixed term')).toBeNull();
  });

  it('keeps a valid server object and drops unknown enum values', () => {
    expect(
      parseFacts({
        contract: 'Fixed term',
        grade: 'P-3',
        duration: null,
        openTo: 'International',
        remote: true,
        modality: 'Remote',
        language: 'French',
        sectors: ['Education'],
        sdgs: [{ goal: 4, name: 'Quality education', colour: '#C5192D' }],
        level: 'Mid-career',
        functions: ['Programme management'],
        rolling: true,
        roles: ['Programme management'],
        sector_primary: [
          {
            id: 'Education (Access & Quality)',
            label: 'Education',
            browse: 'Education',
            fine: 'Education (Access & Quality)',
            provenance: 'job',
          },
        ],
        sdg_primary: [{ goal: 4, name: 'Quality education', colour: '#C5192D', provenance: 'job' }],
        sector_provenance: 'job',
        unknown_future_field: { nested: true },
      }),
    ).toEqual({
      contract: 'Fixed term',
      grade: 'P-3',
      duration: null,
      openTo: 'International',
      remote: true,
      modality: 'Remote',
      language: 'French',
      sectors: ['Education'],
      sdgs: [{ goal: 4, name: 'Quality education', colour: '#C5192D' }],
      level: 'Mid-career',
      functions: ['Programme management'],
      rolling: true,
      roles: ['Programme management'],
      sector_primary: [
        {
          id: 'Education (Access & Quality)',
          label: 'Education',
          browse: 'Education',
          fine: 'Education (Access & Quality)',
          provenance: 'job',
        },
      ],
      sdg_primary: [{ goal: 4, name: 'Quality education', colour: '#C5192D', provenance: 'job' }],
      sector_provenance: 'job',
    });
    expect(parseFacts({ ...EMPTY_FACTS, contract: 'not-a-contract', openTo: 'Everyone' })).toMatchObject({
      contract: null,
      openTo: null,
      language: 'English',
      rolling: false,
    });
    // Wire payload omitting rolling (older backend or minimal payload) defaults to false.
    expect(parseFacts({ contract: null, language: 'English', sectors: [] })).toMatchObject({
      language: 'English',
      rolling: false,
      roles: [],
      sector_primary: [],
      sdg_primary: [],
      sector_provenance: null,
    });
    // Package B2: missing/unknown → ambient English; Wave 1 languages parse.
    expect(parseFacts({ contract: null, sectors: [] })).toMatchObject({ language: 'English' });
    expect(parseFacts({ language: 'German', sectors: [] })).toMatchObject({ language: 'German' });
    expect(parseFacts({ language: 'Swahili', sectors: [] })).toMatchObject({ language: 'Swahili' });
    expect(parseFacts({ language: 'Klingon', sectors: [] })).toMatchObject({ language: 'English' });
    expect(parseFacts({ language: null, sectors: [] })).toMatchObject({ language: 'English' });
  });

  it('accepts provenance fields and EMPTY_FACTS starts with empty sector_primary/roles', () => {
    expect(EMPTY_FACTS.roles).toEqual([]);
    expect(EMPTY_FACTS.sector_primary).toEqual([]);
    expect(EMPTY_FACTS.sdg_primary).toEqual([]);
    expect(EMPTY_FACTS.sector_provenance).toBeNull();
    expect(
      parseFacts({
        sectors: ['Health'],
        sector_primary: [{ id: 'Health', label: 'Health', browse: 'Health', fine: null, provenance: 'org' }],
        sdg_primary: [{ goal: 3, name: 'Good health and well-being', colour: '#4C9F38', provenance: 'org' }],
        roles: ['Operations'],
        sector_provenance: 'org',
      }),
    ).toMatchObject({
      sectors: ['Health'],
      roles: ['Operations'],
      sector_provenance: 'org',
      sector_primary: [{ browse: 'Health', provenance: 'org', fine: null }],
      sdg_primary: [{ goal: 3, provenance: 'org' }],
    });
    expect(sectorProvenanceHint('job')).toBe("This role's programme area.");
    expect(sectorProvenanceHint('org')).toBe(
      'This organisation works in this area; the posting does not place the role more narrowly.',
    );
    expect(SECTOR_FILTER_HINT).toContain('more than one sector');
    expect(SECTOR_FILTER_HINT).toContain('more than the number of open roles');
  });
});

describe('factsOf (client helper; sectors come from the server)', () => {
  it('reads contract, grade, level, and open to; leaves sectors empty for the server', () => {
    const f = factsOf('Education Officer, P-3, Fixed Term, Juba, South Sudan');
    expect(f).toMatchObject({
      contract: 'Fixed term',
      grade: 'P-3',
      level: 'Mid-career',
      openTo: 'International',
      language: 'English',
      remote: false,
      sectors: [],
      sdgs: [],
      roles: [],
      sector_primary: [],
      sector_provenance: null,
    });
  });

  it('reads a national consultancy with its length and home-based work', () => {
    const f = factsOf('National Consultant - Nutrition (11 months), Home-based');
    expect(f).toMatchObject({
      contract: 'Consultancy',
      openTo: 'Nationals',
      duration: '11 months',
      remote: true,
      sectors: [],
      level: null,
    });
  });

  it('treats an internship as entry level', () => {
    expect(factsOf('Internship - Communication (Remote)')).toMatchObject({
      contract: 'Internship',
      level: 'Entry',
      remote: true,
      sectors: [],
    });
  });

  it('reads National Officer letter grades and French adverts', () => {
    expect(factsOf('Chargé(e) de suivi et évaluation, NO-B')).toMatchObject({
      grade: 'NO-B',
      level: 'Mid-career',
      openTo: 'Nationals',
      language: 'French',
      sectors: [],
    });
  });

  it('does not invent sectors from MEL or education-like titles (server owns sectors)', () => {
    expect(factsOf('Monitoring, Evaluation and Learning Officer').sectors).toEqual([]);
    expect(factsOf('Director, Monitoring, Learning, and Evaluation').sectors).toEqual([]);
    expect(factsOf('Director, Monitoring, Evaluation, Accountability, and Learning').sectors).toEqual(
      [],
    );
    expect(factsOf('Monitoring, Evaluation, and Learning Specialist').sectors).toEqual([]);
    expect(factsOf('Education Officer').sectors).toEqual([]);
  });

  it('says "not stated" by leaving a fact empty (language is never null)', () => {
    expect(factsOf('Driver')).toMatchObject({
      contract: null,
      grade: null,
      level: null,
      openTo: null,
      language: 'English',
      sectors: [],
      remote: false,
    });
  });

  it('never-null language; recovers Spanish and French title cues (Package B2)', () => {
    expect(factsOf('Teacher of English').language).toBe('English');
    expect(factsOf('Especialista Senior en Energía').language).toBe('Spanish');
    expect(factsOf('Consultor/a en Finanzas Climáticas').language).toBe('Spanish');
    expect(
      factsOf('Représentant.e Pays pour la République Démocratique de Congo, basé.e à Goma')
        .language,
    ).toBe('French');
    expect(
      factsOf("Un(e) consultant(e) international (e) en Protection de l'Enfance").language,
    ).toBe('French');
    expect(factsOf('Nafasi ya kazi: Afisa Maendeleo').language).toBe('Swahili');
    expect(factsOf('Mitarbeiterin für die Projektleitung').language).toBe('German');
  });

  it('gives the usual experience for UN grades', () => {
    expect(typicalExperience('P-3')).toBe('usually 5+ years’ experience');
    expect(typicalExperience('G-1')).toBe('usually no minimum experience');
    expect(typicalExperience('D-2')).toBe('usually more than 15 years’ experience');
    expect(typicalExperience('NO-B')).toBe('usually 2+ years’ experience');
  });

  it('Package E: contract tip notes title vs listing clash', () => {
    expect(contractChipHint('Specialist, FT', 'Fixed term')).toBe(CONTRACT_HINT['Fixed term']);
    expect(contractChipHint('International Consultant, P-4', 'Fixed term')).toContain(
      'title reads like Consultancy',
    );
    expect(contractChipHint('International Consultant, P-4', 'Fixed term')).toContain(
      "use Fixed term from the employer's listing type",
    );
  });
});
