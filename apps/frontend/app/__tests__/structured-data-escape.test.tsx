/**
 * @jest-environment node
 *
 * T8-01: employer text with "</script>" in the title, organisation, location or description must
 * stay inside the structured-data block of a job page and of a landing page. Each page is rendered
 * to HTML and the script elements are read back like a browser would: the block must be one
 * element, hold no raw "<", and parse to the original text.
 */
import { renderToStaticMarkup } from 'react-dom/server';
import type { ReactElement } from 'react';
import { EMPTY_FACTS } from '@/lib/site/facts';
import type { PublicJob, PublicJobResult } from '@/lib/site/loadPublicJob';
import type { LandingDetail, LandingLoadResult } from '@/lib/site/landings';

jest.mock('next/navigation', () => ({
  notFound: jest.fn(() => {
    throw new Error('NEXT_NOT_FOUND');
  }),
  permanentRedirect: jest.fn(() => {
    throw new Error('NEXT_REDIRECT');
  }),
}));

jest.mock('@/components/site/JobPageView', () => ({ __esModule: true, default: () => null }));
jest.mock('@/components/site/LandingPageView', () => ({ __esModule: true, default: () => null }));
const loadPublicJob = jest.fn<Promise<PublicJobResult>, unknown[]>();
jest.mock('@/lib/site/loadPublicJob', () => ({
  ...jest.requireActual('@/lib/site/loadPublicJob'),
  loadPublicJob: (...args: unknown[]) => loadPublicJob(...args),
}));

const loadLanding = jest.fn<Promise<LandingLoadResult>, unknown[]>();
jest.mock('@/lib/site/landings', () => ({
  ...jest.requireActual('@/lib/site/landings'),
  loadLanding: (...args: unknown[]) => loadLanding(...args),
}));

import JobPage from '@/app/(site)/jobs/[slugId]/page';
import { LandingPage } from '@/lib/site/landingRoute';
import { slugifyJobTitle } from '@/lib/site/jobPath';
import JsonLdScript from '@/components/site/JsonLdScript';

const ID = '11111111-1111-4111-8111-111111111111';
const EVIL = '</script><img src=x onerror=alert(1)>';

const TITLE = `Officer ${EVIL}`;
const ORG = `Org ${EVIL}`;
const LOCATION = `Nairobi ${EVIL}`;
// The job-markup builder collapses whitespace (U+2028 and U+2029 included), so those two
// characters are covered in safeJson.test.ts, not here.
const DESCRIPTION = `Lead work. ${EVIL} <!-- AT&T`;

function evilJob(): PublicJob {
  return {
    id: ID,
    title: TITLE,
    org: ORG,
    location: LOCATION,
    country_iso: 'KE',
    is_remote: false,
    locations: [LOCATION],
    deadline: '2099-12-31',
    apply_url: 'https://example.org/apply',
    last_seen_at: null,
    posted_on: '2026-11-01',
    created_at: '2026-11-02T00:00:00+00:00',
    first_seen_at: null,
    working_end_at: null,
    date_posted: '2026-11-01',
    valid_through: '2099-12-31',
    description: DESCRIPTION,
    contract_type: null,
    work_modality: null,
    salary_range_text: null,
    facts: { ...EMPTY_FACTS },
  };
}

function evilLanding(): LandingDetail {
  return {
    kind: 'org',
    slug: 'evil-org',
    label: ORG,
    count: 1,
    org_count: 1,
    indexable: true,
    path: '/org/evil-org',
    last_seen_at: null,
    jobs: [
      {
        id: ID,
        title: TITLE,
        org: ORG,
        location: LOCATION,
        country_iso: 'KE',
        is_remote: false,
        deadline: null,
        apply_url: 'https://example.org/apply',
        last_seen_at: null,
        facts: { ...EMPTY_FACTS },
      },
    ],
  };
}

/** Every JSON-LD script element as a browser's HTML parser would split it. */
function ldBlocks(html: string): string[] {
  const out: string[] = [];
  const re = /<script type="application\/ld\+json">([\s\S]*?)<\/script>/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(html))) out.push(m[1]);
  return out;
}

function expectInert(html: string, expectedBlocks: number, mustContain: string[]) {
  const blocks = ldBlocks(html);
  expect(blocks).toHaveLength(expectedBlocks);
  // The page has exactly as many closing script tags as blocks: nothing ended one early.
  expect(html.match(/<\/script/gi)).toHaveLength(expectedBlocks);
  // No planted element exists outside a script body.
  expect(html).not.toContain('<img');
  for (const block of blocks) {
    expect(block).not.toMatch(/[<>&\u2028\u2029]/);
    const parsed = JSON.stringify(JSON.parse(block));
    for (const text of mustContain) expect(parsed).toContain(JSON.stringify(text).slice(1, -1));
  }
}

describe('structured data stays inside its script element', () => {
  beforeEach(() => {
    loadPublicJob.mockReset();
    loadLanding.mockReset();
  });

  it('job page: planted text in title, organisation, location and description', async () => {
    loadPublicJob.mockResolvedValue({ kind: 'ok', lifecycle: 'open', job: evilJob() });
    const params = Promise.resolve({ slugId: `${slugifyJobTitle(TITLE)}-${ID}` });
    const element = (await JobPage({ params })) as ReactElement;
    const html = renderToStaticMarkup(element);
    expectInert(html, 1, [TITLE, ORG, LOCATION, DESCRIPTION]);
    expect(html).toContain('"@type":"JobPosting"');
  });

  it('landing page: planted text in the label, titles and organisations', async () => {
    loadLanding.mockResolvedValue({ kind: 'ok', landing: evilLanding() });
    const Page = LandingPage('org');
    const element = (await Page({ params: Promise.resolve({ slug: 'evil-org' }) })) as ReactElement;
    const html = renderToStaticMarkup(element);
    expectInert(html, 1, [ORG, `${TITLE} at ${ORG}`]);
    expect(html).toContain('"@type":"CollectionPage"');
  });

  it('the shared component escapes any data it is given', () => {
    const html = renderToStaticMarkup(<JsonLdScript data={{ name: EVIL }} />);
    expectInert(html, 1, [EVIL]);
  });
});
