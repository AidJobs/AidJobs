/**
 * @jest-environment node
 *
 * T6-05: every dynamic public route must export generateStaticParams (empty is enough) so Next
 * does not force the page fully dynamic and ignore revalidate.
 */
import fs from 'fs';
import path from 'path';

const root = path.resolve(__dirname, '..');

const ROUTES = [
  'jobs/[slugId]/page.tsx',
  'state/[slug]/page.tsx',
  'country/[slug]/page.tsx',
  'org/[slug]/page.tsx',
  'hubs/[slug]/page.tsx',
  'sector/[slug]/page.tsx',
  'role/[slug]/page.tsx',
  'function/[slug]/page.tsx',
] as const;

describe('generateStaticParams on the eight dynamic routes (T6-05)', () => {
  it.each(ROUTES)('%s exports generateStaticParams that returns an empty list', (rel) => {
    const text = fs.readFileSync(path.join(root, '(site)', rel), 'utf8');
    expect(text).toMatch(/export function generateStaticParams\s*\(/);
    // Job page returns []; landing pages call generateEmptyStaticParams().
    expect(text).toMatch(/return\s+(\[\s*\]|generateEmptyStaticParams\s*\(\s*\))/);
  });

  it('the shared helper returns an empty list', async () => {
    const { generateEmptyStaticParams } = await import('@/lib/site/landingRoute');
    expect(generateEmptyStaticParams()).toEqual([]);
  });
});
