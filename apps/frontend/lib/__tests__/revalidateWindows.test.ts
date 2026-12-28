/** @jest-environment node */

import fs from 'fs';
import path from 'path';
import { landingNext } from '@/lib/site/catalogueCache';

const root = path.resolve(__dirname, '../..');

const PAGE_ROUTES = [
  'app/(site)/layout.tsx',
  'app/(site)/page.tsx',
  'app/(site)/about/page.tsx',
  'app/(site)/jobs/[slugId]/page.tsx',
  'app/(site)/state/[slug]/page.tsx',
  'app/(site)/country/[slug]/page.tsx',
  'app/(site)/org/[slug]/page.tsx',
  'app/(site)/hubs/[slug]/page.tsx',
  'app/(site)/sector/[slug]/page.tsx',
  'app/(site)/role/[slug]/page.tsx',
  'app/(site)/function/[slug]/page.tsx',
] as const;

describe('T6-05 ISR quota revalidate windows', () => {
  it.each(PAGE_ROUTES)('%s exports revalidate 21600', (rel) => {
    const text = fs.readFileSync(path.join(root, rel), 'utf8');
    expect(text).toMatch(/export const revalidate = 21600;/);
    expect(text).not.toMatch(/export const revalidate = 600;/);
  });

  it('sitemap routes export revalidate 3600', () => {
    const sitemap = fs.readFileSync(path.join(root, 'app/sitemap.ts'), 'utf8');
    const index = fs.readFileSync(path.join(root, 'app/sitemap-index.xml/route.ts'), 'utf8');
    expect(sitemap).toMatch(/export const revalidate = 3600;/);
    expect(index).toMatch(/export const revalidate = 3600;/);
    expect(index).toContain('s-maxage=3600');
    expect(sitemap).not.toMatch(/export const revalidate = 600;/);
    expect(index).not.toMatch(/export const revalidate = 600;/);
  });

  it('landing fetch revalidate is 21600 with its own tag, not the catalogue tag (R-2)', () => {
    expect(landingNext('country', 'ke')).toEqual({
      revalidate: 21600,
      tags: ['landing:/country/ke', 'landings'],
    });
    expect(landingNext('country', 'ke').tags).not.toContain('catalogue');
  });

  it('llms.txt stays on 3600', () => {
    const llms = fs.readFileSync(path.join(root, 'app/llms.txt/route.ts'), 'utf8');
    expect(llms).toMatch(/export const revalidate = 3600;/);
  });
});
