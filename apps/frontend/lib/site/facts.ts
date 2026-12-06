/**
 * Title-fact display helpers and the wire shape (W-42).
 * Rules run on the server (`app/title_facts.py`). `factsOf` remains for unit parity
 * tests only; the public site uses server `facts` from `/api/search/query`.
 * Sectors, SDGs, and roles come from the server merge (job classifier + org focus);
 * `factsOf` leaves those lists empty.
 */

export type Contract = 'Consultancy' | 'Fixed term' | 'Temporary' | 'Internship' | 'Fellowship';
export type OpenTo = 'International' | 'Nationals';
export type Language =
  | 'English'
  | 'French'
  | 'Spanish'
  | 'Portuguese'
  | 'Arabic'
  | 'Swahili'
  | 'Amharic'
  | 'German';

export type Sdg = { goal: number; name: string; colour: string };

export type SectorProvenance = 'job' | 'org';

export type SectorPrimary = {
  id: string;
  label: string;
  browse: string;
  fine?: string | null;
  provenance: SectorProvenance;
};

export type SdgPrimary = Sdg & { provenance: SectorProvenance };

export type Level = 'Entry' | 'Mid-career' | 'Senior' | 'Leadership' | 'Support staff';

export const LEVELS: Level[] = ['Entry', 'Mid-career', 'Senior', 'Leadership', 'Support staff'];

export const LEVEL_HINT: Record<Level, string> = {
  Entry: 'Internships, UN P-1 and P-2, National Officer NO-1 (NO-A)',
  'Mid-career': 'UN P-3, National Officer NO-2 and NO-3 (NO-B, NO-C)',
  Senior: 'UN P-4 and P-5, National Officer NO-4 and NO-5, or "Senior" in the title',
  Leadership: 'UN D-1 and D-2, or Chief, Head of, Director, Representative in the title',
  'Support staff': 'UN General Service grades G-1 to G-7: locally recruited support roles',
};

/** Public Sector filter labels; same order as backend `core/browse_sectors.py`. */
export const BROWSE_SECTORS = [
  'Health',
  'Education',
  'Protection',
  'WASH & water',
  'Food & agriculture',
  'Climate & nature',
  'Humanitarian',
  'Peace & governance',
  'Economic opportunity',
  'Evidence & learning',
] as const;

export type BrowseSector = (typeof BROWSE_SECTORS)[number];

export type Facts = {
  contract: Contract | null;
  grade: string | null;
  duration: string | null;
  openTo: OpenTo | null;
  remote: boolean;
  /** Honest chip label: Remote, Home-based, Hybrid, or a join — from server detector. */
  modality: string | null;
  /** Always one Wave 1 language from the server detector (Package B2). */
  language: Language;
  sectors: string[];
  sdgs: Sdg[];
  level: Level | null;
  functions: string[];
  rolling: boolean;
  roles: string[];
  sector_primary: SectorPrimary[];
  sdg_primary: SdgPrimary[];
  sector_provenance: SectorProvenance | null;
};

export const EMPTY_FACTS: Facts = {
  contract: null,
  grade: null,
  duration: null,
  openTo: null,
  remote: false,
  modality: null,
  language: 'English',
  sectors: [],
  sdgs: [],
  level: null,
  functions: [],
  rolling: false,
  roles: [],
  sector_primary: [],
  sdg_primary: [],
  sector_provenance: null,
};

const CONTRACTS = new Set<string>(['Consultancy', 'Fixed term', 'Temporary', 'Internship', 'Fellowship']);
const OPEN_TOS = new Set<string>(['International', 'Nationals']);
const LANGUAGES = new Set<string>([
  'English',
  'French',
  'Spanish',
  'Portuguese',
  'Arabic',
  'Swahili',
  'Amharic',
  'German',
]);
const LEVEL_SET = new Set<string>(LEVELS);
const PROVENANCE = new Set<string>(['job', 'org']);

function asStringList(v: unknown): string[] {
  if (!Array.isArray(v)) return [];
  return v.filter((x): x is string => typeof x === 'string');
}

function asSdgList(v: unknown): Sdg[] {
  if (!Array.isArray(v)) return [];
  const out: Sdg[] = [];
  for (const row of v) {
    if (!row || typeof row !== 'object') continue;
    const r = row as Record<string, unknown>;
    if (typeof r.goal !== 'number' || typeof r.name !== 'string' || typeof r.colour !== 'string') continue;
    out.push({ goal: r.goal, name: r.name, colour: r.colour });
  }
  return out;
}

function asSectorPrimaryList(v: unknown): SectorPrimary[] {
  if (!Array.isArray(v)) return [];
  const out: SectorPrimary[] = [];
  for (const row of v) {
    if (!row || typeof row !== 'object') continue;
    const r = row as Record<string, unknown>;
    if (typeof r.id !== 'string' || typeof r.label !== 'string' || typeof r.browse !== 'string') continue;
    if (r.provenance !== 'job' && r.provenance !== 'org') continue;
    const entry: SectorPrimary = {
      id: r.id,
      label: r.label,
      browse: r.browse,
      provenance: r.provenance,
    };
    if (r.fine === null || typeof r.fine === 'string') entry.fine = r.fine;
    out.push(entry);
  }
  return out;
}

function asSdgPrimaryList(v: unknown): SdgPrimary[] {
  if (!Array.isArray(v)) return [];
  const out: SdgPrimary[] = [];
  for (const row of v) {
    if (!row || typeof row !== 'object') continue;
    const r = row as Record<string, unknown>;
    if (typeof r.goal !== 'number' || typeof r.name !== 'string' || typeof r.colour !== 'string') continue;
    if (r.provenance !== 'job' && r.provenance !== 'org') continue;
    out.push({ goal: r.goal, name: r.name, colour: r.colour, provenance: r.provenance });
  }
  return out;
}

/** Parse the server `facts` object; null when missing or not an object. Unknown keys ignored. */
export function parseFacts(raw: unknown): Facts | null {
  if (!raw || typeof raw !== 'object') return null;
  const f = raw as Record<string, unknown>;
  const contract = typeof f.contract === 'string' && CONTRACTS.has(f.contract) ? (f.contract as Contract) : null;
  const openTo = typeof f.openTo === 'string' && OPEN_TOS.has(f.openTo) ? (f.openTo as OpenTo) : null;
  // Package B2: allowlisted language — missing/unknown → ambient English wire fallback.
  const language =
    typeof f.language === 'string' && LANGUAGES.has(f.language)
      ? (f.language as Language)
      : 'English';
  const level = typeof f.level === 'string' && LEVEL_SET.has(f.level) ? (f.level as Level) : null;
  const sector_provenance =
    f.sector_provenance === null
      ? null
      : typeof f.sector_provenance === 'string' && PROVENANCE.has(f.sector_provenance)
        ? (f.sector_provenance as SectorProvenance)
        : null;
  return {
    contract: f.contract === null ? null : contract,
    grade: typeof f.grade === 'string' ? f.grade : null,
    duration: typeof f.duration === 'string' ? f.duration : null,
    openTo: f.openTo === null ? null : openTo,
    remote: f.remote === true,
    modality: typeof f.modality === 'string' && f.modality.trim() ? f.modality.trim() : null,
    language,
    sectors: asStringList(f.sectors),
    sdgs: asSdgList(f.sdgs),
    level: f.level === null ? null : level,
    functions: asStringList(f.functions),
    rolling: f.rolling === true,
    roles: asStringList(f.roles),
    sector_primary: asSectorPrimaryList(f.sector_primary),
    sdg_primary: asSdgPrimaryList(f.sdg_primary),
    sector_provenance,
  };
}

/** Official SDG names and colours; shown as a dot beside dark text, so contrast does not depend on the colour. */
const SDG: Record<number, Sdg> = {
  1: { goal: 1, name: 'No poverty', colour: '#E5243B' },
  2: { goal: 2, name: 'Zero hunger', colour: '#DDA63A' },
  3: { goal: 3, name: 'Good health and well-being', colour: '#4C9F38' },
  4: { goal: 4, name: 'Quality education', colour: '#C5192D' },
  5: { goal: 5, name: 'Gender equality', colour: '#FF3A21' },
  6: { goal: 6, name: 'Clean water and sanitation', colour: '#26BDE2' },
  7: { goal: 7, name: 'Affordable and clean energy', colour: '#FCC30B' },
  8: { goal: 8, name: 'Decent work and economic growth', colour: '#A21942' },
  9: { goal: 9, name: 'Industry, innovation and infrastructure', colour: '#FD6925' },
  10: { goal: 10, name: 'Reduced inequalities', colour: '#DD1367' },
  11: { goal: 11, name: 'Sustainable cities and communities', colour: '#FD9D24' },
  12: { goal: 12, name: 'Responsible consumption and production', colour: '#BF8B2E' },
  13: { goal: 13, name: 'Climate action', colour: '#3F7E44' },
  14: { goal: 14, name: 'Life below water', colour: '#0A97D9' },
  15: { goal: 15, name: 'Life on land', colour: '#56C02B' },
  16: { goal: 16, name: 'Peace, justice and strong institutions', colour: '#00689D' },
  17: { goal: 17, name: 'Partnerships for the goals', colour: '#19486A' },
};

/** Default filter SDG hint per browse sector (null = no single SDG). */
const BROWSE_SECTOR_SDG: Record<BrowseSector, number | null> = {
  Health: 3,
  Education: 4,
  Protection: 16,
  'WASH & water': 6,
  'Food & agriculture': 2,
  'Climate & nature': 13,
  Humanitarian: null,
  'Peace & governance': 16,
  'Economic opportunity': 8,
  'Evidence & learning': null,
};

export const SECTOR_SDG: Record<string, Sdg | null> = Object.fromEntries(
  BROWSE_SECTORS.map((s) => {
    const n = BROWSE_SECTOR_SDG[s];
    return [s, n != null ? SDG[n] : null];
  }),
);

export function sectorProvenanceHint(provenance: SectorProvenance | null | undefined): string {
  if (provenance === 'org') {
    return 'This organisation works in this area; the posting does not place the role more narrowly.';
  }
  return "This role's programme area.";
}

/** Sector filter sheet: option counts can exceed open roles (multi-sector jobs). */
export const SECTOR_FILTER_HINT =
  "A job can count in more than one sector, so these totals can add up to more than the number of open roles. Browse from the role or the organisation's focus.";


export const CONTRACT_HINT: Record<Contract, string> = {
  Consultancy: 'A consultancy contract for a set task and period',
  'Fixed term': 'A staff contract for a fixed period, usually renewable',
  Temporary: 'A temporary appointment, usually under a year',
  Internship: 'An internship for students or recent graduates',
  Fellowship: 'A fellowship programme',
};

/** Title-read contract when it clashes with the stored listing type (Package E). */
export function contractChipHint(title: string, contract: Contract): string {
  const fromTitle = contractOf(title);
  if (fromTitle && fromTitle !== contract) {
    return `The title reads like ${fromTitle}, but we use ${contract} from the employer's listing type`;
  }
  return CONTRACT_HINT[contract];
}

export function contractOf(t: string): Contract | null {
  if (/\bintern(ship)?\b|\bstagiaire\b|\bpasant[ií]a\b|\bestagi[aá]rio/i.test(t)) return 'Internship';
  if (/\bfellow(ship)?\b/i.test(t)) return 'Fellowship';
  if (/consult(ant|ancy|ante|ance|oría|oria|or)\b|\bconsultor/i.test(t)) return 'Consultancy';
  if (/\bTA\b|temporary|temporaire|\b364 days\b/i.test(t)) return 'Temporary';
  if (/\bFT\b|fixed[- ]term|\bFTA\b|continuing|permanent/i.test(t)) return 'Fixed term';
  return null;
}

function gradeOf(t: string): string | null {
  const m = t.match(/\b(P|NO|G|GS|D)[- ]?([1-7]|[A-E])\b/);
  if (!m) return null;
  return `${m[1] === 'GS' ? 'G' : m[1]}-${m[2]}`;
}

/** National Officer grades appear as NO-1..NO-5 or NO-A..NO-E; both mean the same level. */
const NO_STEP: Record<string, number> = { A: 1, B: 2, C: 3, D: 4, E: 5, '1': 1, '2': 2, '3': 3, '4': 4, '5': 5 };

function levelOf(title: string, grade: string | null, contract: Contract | null): Level | null {
  if (contract === 'Internship' || contract === 'Fellowship') return 'Entry';
  if (grade) {
    const [k, v] = grade.split('-');
    const n = Number(v);
    if (k === 'P') return n <= 2 ? 'Entry' : n === 3 ? 'Mid-career' : 'Senior';
    if (k === 'D') return 'Leadership';
    if (k === 'G') return 'Support staff';
    if (k === 'NO') {
      const step = NO_STEP[v];
      if (step) return step === 1 ? 'Entry' : step <= 3 ? 'Mid-career' : 'Senior';
    }
  }
  if (/\b(chief|head of|director|representative)\b/i.test(title)) return 'Leadership';
  if (/\bsenior\b/i.test(title)) return 'Senior';
  return null;
}

/**
 * Minimum years of relevant experience at step I, with a master's degree:
 * UN Secretariat guidelines (P and D, General Service with secondary education)
 * and UNICEF Careers (National Officer). Agencies vary; shown as "usually".
 */
const MIN_YEARS: Record<string, Record<string, number>> = {
  P: { '1': 0, '2': 2, '3': 5, '4': 7, '5': 10 },
  D: { '1': 15, '2': 15 },
  NO: { '1': 1, '2': 2, '3': 5, '4': 8, '5': 10 },
  G: { '1': 0, '2': 1, '3': 2, '4': 3, '5': 5, '6': 7, '7': 10 },
};

export function typicalExperience(grade: string): string | null {
  const [k, v] = grade.split('-');
  const key = k === 'NO' ? String(NO_STEP[v] ?? '') : v;
  const years = MIN_YEARS[k]?.[key];
  if (years === undefined) return null;
  if (years === 0) return 'usually no minimum experience';
  if (k === 'D' && v === '2') return 'usually more than 15 years’ experience';
  return `usually ${years}+ years’ experience`;
}

function durationOf(t: string): string | null {
  const m = t.match(/(\d+(?:[.,]\d+)?)\s*(months?|mois|meses|weeks?|semaines|days?|jours)\b/i);
  if (!m) return null;
  const n = m[1].replace(',', '.');
  const unit = m[2].toLowerCase();
  const en = /^mo|^mes/.test(unit) ? 'month' : /^w|^sem/.test(unit) ? 'week' : 'day';
  return `${n} ${en}${n === '1' ? '' : 's'}`;
}

function openToOf(t: string, grade: string | null): OpenTo | null {
  if (/international candidates only|open (for|to) international/i.test(t)) return 'International';
  if (/nationals? only|open to nationals|ressortissants|\bnational consultant|\(national\)|national\)/i.test(t)) return 'Nationals';
  if (grade && /^(NO|G)-/.test(grade)) return 'Nationals';
  if (grade && /^(P|D)-/.test(grade)) return 'International';
  return null;
}

/** Title cues for unit parity with `contracts/advert_language.py` (never null). */
function languageOf(t: string): Language {
  if (/[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]{3,}/.test(t)) return 'Arabic';
  if (/[\u1200-\u137F\u1380-\u139F\u2D80-\u2DDF]{3,}/.test(t)) return 'Amharic';
  if (/\b(estagi[aá]rio|comunica[cç][aã]o|apoio|portugu[eê]s|desenvolvimento|projetos?|coordena[cç][aã]o)\b/i.test(t)) {
    return 'Portuguese';
  }
  if (
    /\b(niñez|metodol[oó]gic[ao]|consultor[ií]a|estrategia|fortalecimiento|especialista|coordinador(?:\/a|a)?|asistente|consultor(?:\/a|a)?|t[eé]cnico(?:\([aA]\)|\/a|a)?|oficial de|investigaci[oó]n|desarrollo|finanzas|monitoreo|evaluaci[oó]n|gobernanza|salvaguarda|pasant[ií]a|postulaci[oó]n|ayudante|auxiliar(?:es)?|para la|para el|para los|para las|del proyecto|energ[ií]a|conservaci[oó]n|resguardos|ind[ií]genas|seguridad alimentaria|bolsa de talento)\b/i.test(
      t,
    )
  ) {
    return 'Spanish';
  }
  if (
    /\b(charg[eé](?:\.?e|\(e\))?|officier|sant[eé]|appui|suivi|formateurs?|consultance|consultants?(?:\(e\))?|consultante?|enfants|enfance|mise en oeuvre|postes|sp[eé]cialiste|repr[eé]sentant(?:\.?e|\(e\))?|responsable|associ[eé](?:\.?e|\(e\))?|conformit[eé]|bas[eé](?:\.?e|\(e\))?|basée|t[eé]l[eé]travail|d[eé]placement|[eé]laboration|droits des|et)\b/i.test(
      t,
    ) &&
    /[éèàçêîôûù]|\b(des|du|pour)\b|\([eE]\)/.test(t)
  ) {
    return 'French';
  }
  if (
    /\b(mitarbeiter(?:in)?|stellenausschreibung|bewerbung|vollzeit|teilzeit|projektleiter(?:in)?|sachbearbeiter(?:in)?|entwicklungshilfe|humanit[aä]re|f[uü]r\s+die|und\s+der|gesch[aä]ftsf[uü]hrer)\b|[äöüß]/i.test(
      t,
    )
  ) {
    return 'German';
  }
  if (
    /\b(nafasi\s+ya\s+kazi|maombi|mwajiriwa|kazi\s+ya|afisa|mratibu|meneja|mkurugenzi|maendeleo|jamii|afya\s+ya\s+umma|elimu|ulinzi|kwa\s+ajili\s+ya|katika\s+nchi|waombaji)\b/i.test(
      t,
    )
  ) {
    return 'Swahili';
  }
  return 'English';
}

/**
 * Lightweight client helper for non-sector title facts (unit parity).
 * Sectors / SDGs / roles are empty — the server merge is the source of truth.
 */
export function factsOf(title: string): Facts {
  const grade = gradeOf(title);
  const contract = contractOf(title);
  return {
    contract,
    grade,
    duration: durationOf(title),
    openTo: openToOf(title, grade),
    remote: /\bremote(ly)?\b|home[- ]based|work from home|télétravail|remoto|hybrid/i.test(title),
    modality: /\bhome[- ]based|work from home|wfh/i.test(title)
      ? 'Home-based'
      : /\bhybrid\b/i.test(title)
        ? 'Hybrid'
        : /\bremote(ly)?\b|télétravail|remoto/i.test(title)
          ? 'Remote'
          : null,
    language: languageOf(title),
    sectors: [],
    sdgs: [],
    level: levelOf(title, grade, contract),
    functions: [],
    rolling: false,
    roles: [],
    sector_primary: [],
    sdg_primary: [],
    sector_provenance: null,
  };
}

export function gradeHint(grade: string): string {
  const [k, n] = grade.split('-');
  const exp = typicalExperience(grade);
  const tail = exp ? `; ${exp} (UN standard with a master’s degree; agencies vary)` : '';
  if (k === 'P') return `UN Professional grade ${grade}: internationally recruited${tail}`;
  if (k === 'D') return `UN Director grade ${grade}${tail}`;
  if (k === 'NO') return `UN National Officer grade ${grade}: for nationals of the country${tail}`;
  if (k === 'G') return `UN General Service grade ${grade}: locally recruited${tail}`;
  return `Grade ${n}`;
}
