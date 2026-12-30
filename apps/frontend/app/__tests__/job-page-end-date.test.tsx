/**
 * @jest-environment node
 *
 * Owner decision, 30 December 2026: a job without an employer deadline shows no end date and
 * sends no validThrough. The real page, view and JSON-LD are rendered from a backend payload
 * that still carries the backend's own end date (working_end_at / valid_through).
 */
import type { ReactElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import type { PublicJobLifecycle, PublicJobResult } from '@/lib/site/loadPublicJob';

jest.mock('next/navigation', () => ({
  notFound: jest.fn(() => {
    throw new Error('NEXT_NOT_FOUND');
  }),
  permanentRedirect: jest.fn(() => {
    throw new Error('NEXT_REDIRECT');
  }),
}));

const loadPublicJob = jest.fn<Promise<PublicJobResult>, unknown[]>();
jest.mock('@/lib/site/loadPublicJob', () => ({
  ...jest.requireActual('@/lib/site/loadPublicJob'),
  loadPublicJob: (...args: unknown[]) => loadPublicJob(...args),
}));

import JobPage, { generateMetadata } from '@/app/(site)/jobs/[slugId]/page';
import { mapJob } from '@/lib/site/loadPublicJob';

const ID = '11111111-1111-4111-8111-111111111111';
const params = Promise.resolve({ slugId: `field-officer-${ID}` });
const ROLLING = 'Rolling · Open until filled';
const NONE = 'No deadline listed';

function serve(lifecycle: PublicJobLifecycle, over: Record<string, unknown> = {}) {
  const job = mapJob({
    id: ID,
    title: 'Field Officer',
    org_name: 'Example Nonprofit',
    location_raw: 'Nairobi',
    country_iso: 'KE',
    is_remote: false,
    locations: ['Nairobi'],
    deadline: null,
    apply_url: 'https://example.org/apply',
    last_seen_at: '2026-12-01T00:00:00+00:00',
    posted_on: '2026-11-01',
    created_at: '2026-11-02T00:00:00+00:00',
    first_seen_at: '2026-11-02T00:00:00+00:00',
    working_end_at: '2027-01-01',
    date_posted: '2026-11-01',
    valid_through: '2027-01-01',
    description: 'A field officer role.',
    facts: {},
    ...over,
  });
  if (!job) throw new Error('fixture did not map');
  loadPublicJob.mockResolvedValue({ kind: 'ok', lifecycle, job });
}

const DATED = { deadline: '2026-12-15', valid_through: '2026-12-15', working_end_at: null };
const FIRST_SEEN = { posted_on: null, date_posted: '2026-11-02' };
const IS_ROLLING = { facts: { rolling: true } };

/** The meta rows under each copy of the title (phone and desktop), and the JSON-LD blocks. */
async function render() {
  const html = renderToStaticMarkup((await JobPage({ params })) as ReactElement);
  const ld = [...html.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)].map(
    (m) => JSON.parse(m[1]) as Record<string, unknown>,
  );
  const copies = html.split('</h1>').slice(1);
  expect(copies).toHaveLength(2);
  const rows = copies.map((copy) =>
    [...copy.matchAll(/<div class="flex items-center gap-2"><svg[\s\S]*?<\/svg>([\s\S]*?)<\/div>/g)].map(
      (m) => m[1].replace(/<[^>]+>/g, ''),
    ),
  );
  expect(rows[1]).toEqual(rows[0]);
  return { html, ld, rows: rows[0] };
}

function expectNoInventedDate(html: string) {
  expect(html).not.toMatch(/Open until (?!filled)/);
  expect(html).not.toContain('1 Jan 2027');
  expect(html).not.toContain('2027-01-01');
}

describe('job page end date', () => {
  beforeEach(() => loadPublicJob.mockReset());

  it('open without a deadline: "No deadline listed" and no validThrough', async () => {
    serve('open');
    const { html, ld, rows } = await render();
    expect(rows).toEqual(['Nairobi', NONE, 'Posted Sun 1 Nov 2026']);
    expect(ld).toHaveLength(1);
    expect(ld[0].datePosted).toBe('2026-11-01');
    expect(ld[0]).not.toHaveProperty('validThrough');
    expectNoInventedDate(html);
  });

  it('open without a deadline or posting date: keeps First seen', async () => {
    serve('open', FIRST_SEEN);
    const { html, ld, rows } = await render();
    expect(rows).toEqual(['Nairobi', NONE, 'First seen Mon 2 Nov 2026']);
    expect(ld[0].datePosted).toBe('2026-11-02');
    expect(ld[0]).not.toHaveProperty('validThrough');
    expectNoInventedDate(html);
  });

  it('rolling without a deadline: the rolling label and no validThrough', async () => {
    serve('open', IS_ROLLING);
    const { html, ld, rows } = await render();
    expect(rows).toEqual(['Nairobi', ROLLING, 'Posted Sun 1 Nov 2026']);
    expect(ld[0].datePosted).toBe('2026-11-01');
    expect(ld[0]).not.toHaveProperty('validThrough');
    expectNoInventedDate(html);
  });

  it.each([
    ['plain', {}],
    ['rolling', IS_ROLLING],
    ['without backend end dates', { working_end_at: null, valid_through: null }],
  ])('closed without a deadline (%s): "Closed" with no date', async (_name, over) => {
    serve('closed', over);
    const { html, ld, rows } = await render();
    expect(rows).toEqual(['Nairobi', 'Closed', 'Posted Sun 1 Nov 2026']);
    expect(ld).toHaveLength(0);
    expectNoInventedDate(html);
  });

  it('open with a deadline: shows it and sends it as validThrough', async () => {
    serve('open', { ...DATED, ...IS_ROLLING });
    const { ld, rows } = await render();
    expect(rows).toEqual(['Nairobi', 'Closes Tue 15 Dec 2026', 'Posted Sun 1 Nov 2026']);
    expect(ld[0].datePosted).toBe('2026-11-01');
    expect(ld[0].validThrough).toBe('2026-12-15T23:59:59');
  });

  it('closed with a deadline: shows "Closed" with that date', async () => {
    serve('closed', DATED);
    const { ld, rows } = await render();
    expect(rows).toEqual(['Nairobi', 'Closed Tue 15 Dec 2026', 'Posted Sun 1 Nov 2026']);
    expect(ld).toHaveLength(0);
  });

  it('metadata carries no invented date', async () => {
    serve('open', { description: null });
    expectNoInventedDate(JSON.stringify(await generateMetadata({ params })));
  });
});
