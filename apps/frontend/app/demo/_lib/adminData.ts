/**
 * Admin demo figures, copied from the progress ledger as of 30 November 2026.
 * Times are UTC. Labelled demo data only — nothing here calls production.
 */

export type CrawlStatus = 'ok' | 'warn' | 'partial' | 'failed';

export type CrawlRun = {
  id: string;
  sourceId: string;
  source: string;
  when: string;
  status: CrawlStatus;
  found: number;
  inserted: number;
  updated: number;
  expired: number;
  rejected: number;
  seconds: number;
  message: string;
  reader?: string;
  listingComplete?: boolean | null;
  fill?: {
    deadline?: number;
    description?: number;
    country?: number;
    city?: number;
  };
  rejectionReasons?: Array<{ reason: string; count: number }>;
};

export type SourceStatus = 'active' | 'paused' | 'pending';
export type SourceType = 'html' | 'rss' | 'api';
export type ListingResult = 'complete' | 'partial' | 'uncounted' | 'failed' | 'paused';

export type DemoSource = {
  id: string;
  org: string;
  url: string;
  type: SourceType;
  reader: string;
  status: SourceStatus;
  schedule: string;
  lastCrawl: string;
  nextCrawl: string | null;
  result: ListingResult;
  found: number;
  expected: number | null;
  rejected: number;
  failures: number;
  health: number;
  note: string;
};

export const DEMO_AS_OF = '30 November 2026';
export const DEMO_AS_OF_SHORT = '30 Nov 2026';

export const TOTALS = {
  /** Rough open count from ledger: 545 active after city backfill, then +50 One Acre, +478 UN, −1 ICRC expiry. */
  openOnSite: 1072,
  allRows: 1520,
  active: 1072,
  expired: 552,
  sourcesTotal: 18,
  sourcesLive: 17,
  sourcesPaused: 1,
  addedThisWeek: 528,
  needsReview: 2,
};

export const SOURCES: DemoSource[] = [
  {
    id: 'un-careers',
    org: 'United Nations',
    url: 'https://careers.un.org/jobfeed',
    type: 'rss',
    reader: 'un-careers-feed',
    status: 'active',
    schedule: 'Every 3 days',
    lastCrawl: '30 Nov 18:41',
    nextCrawl: '3 Dec 18:41',
    result: 'uncounted',
    found: 478,
    expected: 478,
    rejected: 0,
    failures: 0,
    health: 92,
    note: 'First crawl after activation: 478 inserted; feed has no catalogue total so listing is not counted.',
  },
  {
    id: 'iita',
    org: 'International Institute of Tropical Agriculture (IITA)',
    url: 'https://apply.workable.com/iita/',
    type: 'api',
    reader: 'workable-feed',
    status: 'active',
    schedule: 'Every 3 days',
    lastCrawl: '28 Nov',
    nextCrawl: '1 Dec',
    result: 'complete',
    found: 69,
    expected: 69,
    rejected: 0,
    failures: 0,
    health: 96,
    note: 'Workable public feed; listing complete on one page.',
  },
  {
    id: 'evidence-action',
    org: 'Evidence Action',
    url: 'https://apply.workable.com/evidence-action/',
    type: 'api',
    reader: 'workable-feed',
    status: 'active',
    schedule: 'Every 3 days',
    lastCrawl: '28 Nov',
    nextCrawl: '1 Dec',
    result: 'complete',
    found: 60,
    expected: 60,
    rejected: 0,
    failures: 0,
    health: 95,
    note: 'Workable public feed; listing complete.',
  },
  {
    id: 'impact',
    org: 'IMPACT Initiatives',
    url: 'https://impactinitiatives.teamtailor.com/jobs',
    type: 'api',
    reader: 'teamtailor-feed',
    status: 'active',
    schedule: 'Every 3 days',
    lastCrawl: '28 Nov',
    nextCrawl: '1 Dec',
    result: 'uncounted',
    found: 55,
    expected: null,
    rejected: 4,
    failures: 0,
    health: 84,
    note: '51 inserted; 4 rejected as no_qualifying_structured_evidence. Teamtailor RSS has no catalogue total.',
  },
  {
    id: 'one-acre',
    org: 'One Acre Fund',
    url: 'https://job-boards.greenhouse.io/oneacrefund',
    type: 'api',
    reader: 'greenhouse-feed',
    status: 'active',
    schedule: 'Every 3 days',
    lastCrawl: '30 Nov 12:00',
    nextCrawl: '3 Dec 12:00',
    result: 'complete',
    found: 50,
    expected: 50,
    rejected: 0,
    failures: 0,
    health: 97,
    note: 'Onboarded after Greenhouse root-path vacancy URLs were admitted (PR #250).',
  },
  {
    id: 'world-relief',
    org: 'World Relief',
    url: 'https://jobs.lever.co/wr',
    type: 'api',
    reader: 'lever-feed',
    status: 'active',
    schedule: 'Every 3 days',
    lastCrawl: '28 Nov',
    nextCrawl: '1 Dec',
    result: 'complete',
    found: 42,
    expected: 42,
    rejected: 0,
    failures: 0,
    health: 94,
    note: 'Lever public feed; listing complete.',
  },
  {
    id: 'cimmyt',
    org: 'CIMMYT',
    url: 'https://apply.workable.com/cimmyt-1/',
    type: 'api',
    reader: 'workable-feed',
    status: 'active',
    schedule: 'Every 3 days',
    lastCrawl: '28 Nov',
    nextCrawl: '1 Dec',
    result: 'complete',
    found: 39,
    expected: 39,
    rejected: 0,
    failures: 0,
    health: 94,
    note: 'Workable public feed; listing complete.',
  },
  {
    id: 'street-child',
    org: 'Street Child',
    url: 'https://apply.workable.com/streetchildcareers/',
    type: 'api',
    reader: 'workable-feed',
    status: 'active',
    schedule: 'Every 3 days',
    lastCrawl: '28 Nov',
    nextCrawl: '1 Dec',
    result: 'complete',
    found: 39,
    expected: 39,
    rejected: 0,
    failures: 0,
    health: 94,
    note: 'Workable public feed; listing complete.',
  },
  {
    id: 'givedirectly',
    org: 'GiveDirectly',
    url: 'https://job-boards.greenhouse.io/givedirectly',
    type: 'api',
    reader: 'greenhouse-feed',
    status: 'active',
    schedule: 'Every 3 days',
    lastCrawl: '28 Nov',
    nextCrawl: '1 Dec',
    result: 'complete',
    found: 20,
    expected: 20,
    rejected: 0,
    failures: 0,
    health: 96,
    note: 'Greenhouse public board; listing complete.',
  },
  {
    id: 'clinton',
    org: 'Clinton Foundation',
    url: 'https://job-boards.greenhouse.io/clintonfoundation',
    type: 'api',
    reader: 'greenhouse-feed',
    status: 'active',
    schedule: 'Every 3 days',
    lastCrawl: '28 Nov',
    nextCrawl: '1 Dec',
    result: 'complete',
    found: 17,
    expected: 17,
    rejected: 0,
    failures: 0,
    health: 95,
    note: 'Greenhouse public board; listing complete.',
  },
  {
    id: 'technopolis',
    org: 'Technopolis Group',
    url: 'https://technopolis-group.jobs.personio.com/',
    type: 'api',
    reader: 'personio-feed',
    status: 'active',
    schedule: 'Every 3 days',
    lastCrawl: '28 Nov',
    nextCrawl: '1 Dec',
    result: 'complete',
    found: 13,
    expected: 13,
    rejected: 0,
    failures: 0,
    health: 93,
    note: 'Personio public feed; listing complete.',
  },
  {
    id: 'icrc',
    org: 'ICRC (or International Committee of the Red Cross)',
    url: 'https://careers.icrc.org/go/Global-Opportunities/8821501/',
    type: 'html',
    reader: 'successfactors',
    status: 'active',
    schedule: 'Every 3 days',
    lastCrawl: '30 Nov 09:03',
    nextCrawl: '1 Dec 22:11',
    result: 'complete',
    found: 11,
    expected: 11,
    rejected: 0,
    failures: 0,
    health: 88,
    note: 'Counting crawl ok; 1 expired by absence (Health Delegate). Canary: reader changed from general to successfactors.',
  },
  {
    id: 'winrock',
    org: 'Winrock International',
    url: 'https://job-boards.greenhouse.io/winrock',
    type: 'api',
    reader: 'greenhouse-feed',
    status: 'active',
    schedule: 'Every 3 days',
    lastCrawl: '28 Nov',
    nextCrawl: '1 Dec',
    result: 'complete',
    found: 9,
    expected: 9,
    rejected: 0,
    failures: 0,
    health: 95,
    note: 'Greenhouse public board; listing complete.',
  },
  {
    id: 'givewell',
    org: 'GiveWell',
    url: 'https://job-boards.greenhouse.io/givewell',
    type: 'api',
    reader: 'greenhouse-feed',
    status: 'active',
    schedule: 'Every 3 days',
    lastCrawl: '28 Nov',
    nextCrawl: '1 Dec',
    result: 'complete',
    found: 7,
    expected: 7,
    rejected: 0,
    failures: 0,
    health: 96,
    note: 'Greenhouse public board; listing complete.',
  },
  {
    id: 'msf-usa',
    org: 'Médecins Sans Frontières USA',
    url: 'https://job-boards.greenhouse.io/msfcareers',
    type: 'api',
    reader: 'greenhouse-feed',
    status: 'active',
    schedule: 'Every 3 days',
    lastCrawl: '28 Nov',
    nextCrawl: '1 Dec',
    result: 'complete',
    found: 5,
    expected: 5,
    rejected: 0,
    failures: 0,
    health: 97,
    note: 'Greenhouse public board; listing complete.',
  },
  {
    id: 'cdp',
    org: 'CDP Worldwide',
    url: 'https://cdpworldwide.teamtailor.com/',
    type: 'api',
    reader: 'teamtailor-feed',
    status: 'active',
    schedule: 'Every 3 days',
    lastCrawl: '28 Nov',
    nextCrawl: '1 Dec',
    result: 'uncounted',
    found: 2,
    expected: null,
    rejected: 0,
    failures: 0,
    health: 90,
    note: 'Teamtailor RSS has no catalogue total.',
  },
  {
    id: 'unicef',
    org: 'UNICEF',
    url: 'https://jobs.unicef.org/en-us/listing/',
    type: 'html',
    reader: 'sites-engine',
    status: 'active',
    schedule: 'Every 3 days',
    lastCrawl: '30 Oct 15:55',
    nextCrawl: null,
    result: 'partial',
    found: 120,
    expected: 286,
    rejected: 1,
    failures: 0,
    health: 48,
    note: 'Listing partial: 6 pages, expected 286; AWS WAF challenge on page 7 after one retry (W-04).',
  },
  {
    id: 'oxfam',
    org: 'Oxfam GB',
    url: 'https://jobs.oxfam.org.uk/jobs/home/',
    type: 'html',
    reader: 'general',
    status: 'paused',
    schedule: 'Every 3 days',
    lastCrawl: '27 Nov 06:53',
    nextCrawl: null,
    result: 'paused',
    found: 0,
    expected: null,
    rejected: 0,
    failures: 4,
    health: 22,
    note: 'Paused 28 Nov after repeated AWS WAF challenges (HTTP 202). Last run failed; nothing changed.',
  },
];

export const RUNS: CrawlRun[] = [
  {
    id: 'a5f71e28',
    sourceId: 'un-careers',
    source: 'United Nations',
    when: '30 Nov 18:41',
    status: 'warn',
    found: 478,
    inserted: 478,
    updated: 0,
    expired: 0,
    rejected: 0,
    seconds: 0,
    message: '478 found, 478 inserted; listing partial (not counted): UN careers feed has no catalogue total',
    reader: 'un-careers-feed',
    listingComplete: false,
    fill: { deadline: 100, description: 100, country: 86, city: 85.4 },
  },
  {
    id: 'oneacre-first',
    sourceId: 'one-acre',
    source: 'One Acre Fund',
    when: '30 Nov 12:00',
    status: 'ok',
    found: 50,
    inserted: 50,
    updated: 0,
    expired: 0,
    rejected: 0,
    seconds: 0,
    message: '50 found; listing complete: 1 page, expected 50',
    reader: 'greenhouse-feed',
    listingComplete: true,
  },
  {
    id: 'cc7f4fc1',
    sourceId: 'icrc',
    source: 'ICRC',
    when: '30 Nov 09:03',
    status: 'ok',
    found: 11,
    inserted: 0,
    updated: 11,
    expired: 1,
    rejected: 0,
    seconds: 0,
    message: 'Listing complete (1 page, expected 11); expired 1 by absence; canary: reader changed from general to successfactors',
    reader: 'successfactors',
    listingComplete: true,
  },
  {
    id: '539a62ac',
    sourceId: 'oxfam',
    source: 'Oxfam GB',
    when: '27 Nov 06:53',
    status: 'failed',
    found: 0,
    inserted: 0,
    updated: 0,
    expired: 0,
    rejected: 0,
    seconds: 0,
    message: 'Refused: HTTP 202 (AWS WAF challenge)',
    reader: 'general',
    listingComplete: null,
  },
  {
    id: 'impact-first',
    sourceId: 'impact',
    source: 'IMPACT Initiatives',
    when: '28 Nov',
    status: 'ok',
    found: 55,
    inserted: 51,
    updated: 0,
    expired: 0,
    rejected: 4,
    seconds: 0,
    message: '55 found, 51 inserted; 4 rejected as no_qualifying_structured_evidence',
    reader: 'teamtailor-feed',
    listingComplete: false,
    rejectionReasons: [{ reason: 'no_qualifying_structured_evidence', count: 4 }],
  },
  {
    id: 'iita-first',
    sourceId: 'iita',
    source: 'IITA',
    when: '28 Nov',
    status: 'ok',
    found: 69,
    inserted: 69,
    updated: 0,
    expired: 0,
    rejected: 0,
    seconds: 0,
    message: '69 found, 69 inserted; listing complete: 1 page, expected 69',
    reader: 'workable-feed',
    listingComplete: true,
  },
  {
    id: 'unicef-30oct',
    sourceId: 'unicef',
    source: 'UNICEF',
    when: '30 Oct 15:55',
    status: 'warn',
    found: 120,
    inserted: 119,
    updated: 0,
    expired: 0,
    rejected: 1,
    seconds: 0,
    message: 'Listing partial: 6 pages, expected 286, stopped: HTTP 202 on page 7 after one retry',
    reader: 'sites-engine',
    listingComplete: false,
    rejectionReasons: [{ reason: 'membership', count: 1 }],
  },
];

/** Jobs found per crawl, oldest first, for the sparklines. */
export const FOUND_HISTORY: Record<string, number[]> = {
  'un-careers': [478],
  iita: [69],
  'evidence-action': [60],
  impact: [55],
  'one-acre': [0, 50],
  'world-relief': [42],
  cimmyt: [39],
  'street-child': [39],
  givedirectly: [20],
  clinton: [17],
  technopolis: [13],
  icrc: [34, 32, 11, 11, 11],
  winrock: [9],
  givewell: [7],
  'msf-usa': [5],
  cdp: [2],
  unicef: [39, 39, 20, 120, 0, 120, 120],
  oxfam: [5, 6, 0, 0],
};

export type StageCard = { name: string; detail: string; item?: string };

export const STAGES: Array<{ stage: string; cards: StageCard[] }> = [
  {
    stage: 'Held / next readers',
    cards: [
      { name: 'Islamic Relief USA', detail: '0/49 admitted on general HTML probe', item: 'Batch 4' },
      { name: 'IIX', detail: '0/37 admitted on general HTML probe', item: 'Batch 4' },
      { name: 'BURN Manufacturing', detail: '0/35 admitted; needs a platform reader', item: 'Batch 4' },
      { name: 'Church World Service', detail: '3/22 admitted on general HTML', item: 'Batch 4' },
      { name: 'Workday cool-down hosts', detail: 'Robots re-check recorded; reader growth continues', item: 'W-41' },
    ],
  },
  {
    stage: 'Live',
    cards: [
      { name: 'United Nations', detail: '478 jobs · RSS feed · uncounted listing' },
      { name: 'One Acre Fund', detail: '50 jobs · Greenhouse · complete' },
      { name: 'IITA', detail: '69 jobs · Workable · complete' },
      { name: 'ICRC', detail: '11 active · SuccessFactors · complete' },
      { name: '13 other public feeds', detail: 'Greenhouse, Lever, Personio, Teamtailor, Workable' },
    ],
  },
  {
    stage: 'Needs attention',
    cards: [
      { name: 'Oxfam GB', detail: 'Paused: AWS WAF HTTP 202', item: 'Open route' },
      { name: 'UNICEF', detail: '120 of 286 jobs: WAF on page 7', item: 'W-04' },
    ],
  },
  {
    stage: 'Skipped (0 open)',
    cards: [
      { name: 'Trócaire', detail: '0 open jobs on probe day', item: 'Batch 1–3' },
      { name: 'Rise Against Hunger', detail: '0 open jobs on probe day', item: 'Batch 1–3' },
      { name: 'Action Against Hunger USA', detail: '0 open jobs on probe day', item: 'Batch 1–3' },
    ],
  },
];

export const ALERTS: Array<{ tone: 'red' | 'amber'; text: string }> = [
  { tone: 'red', text: 'Oxfam GB paused after repeated AWS WAF challenges (HTTP 202). Route still open.' },
  { tone: 'amber', text: 'UNICEF listing partial: 120 of 286 jobs read (WAF on page 7).' },
  { tone: 'amber', text: 'United Nations first crawl: listing not counted (feed has no catalogue total); 478 inserted.' },
  { tone: 'amber', text: 'aidjobs.app still waiting on launch check; public site is /v2 on Vercel meanwhile.' },
];

/** W-40 add-source flow, shown as done for the recent public-feed batch. */
export const CHECKLIST: Array<{ step: string; done: boolean }> = [
  { step: 'Probe listing URL (reader + admit counts)', done: true },
  { step: 'Add as pending with org type', done: true },
  { step: 'Activate and first crawl', done: true },
  { step: 'Crawl review (found / insert / reject / fill)', done: true },
];

export const PROBE_EXAMPLES: Array<{ url: string; reader: string; admitted: string; note: string }> = [
  { url: 'https://careers.un.org/jobfeed', reader: 'rss / un-careers-feed', admitted: '478 / 478', note: 'Part B onboard, 30 Nov' },
  { url: 'https://job-boards.greenhouse.io/oneacrefund', reader: 'api / greenhouse-feed', admitted: '50 / 50', note: 'After root-path gh_jid admit' },
];

export function liveSources(): DemoSource[] {
  return SOURCES.filter((s) => s.status === 'active');
}

export function pausedSources(): DemoSource[] {
  return SOURCES.filter((s) => s.status === 'paused');
}

export function dashboardSources(): DemoSource[] {
  const priority = ['un-careers', 'one-acre', 'icrc', 'unicef', 'oxfam', 'iita'];
  const ranked = [...SOURCES].sort((a, b) => {
    const ai = priority.indexOf(a.id);
    const bi = priority.indexOf(b.id);
    if (ai === -1 && bi === -1) return b.found - a.found;
    if (ai === -1) return 1;
    if (bi === -1) return -1;
    return ai - bi;
  });
  return ranked.slice(0, 6);
}

export function upcomingCrawls(): DemoSource[] {
  return SOURCES.filter((s) => s.nextCrawl)
    .sort((a, b) => String(a.nextCrawl).localeCompare(String(b.nextCrawl)))
    .slice(0, 6);
}

export function crawlById(id: string): CrawlRun | undefined {
  return RUNS.find((r) => r.id === id);
}
