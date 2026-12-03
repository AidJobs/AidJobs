import { SITE_URL } from '@/lib/site/siteUrl';

export const revalidate = 3600;

/** Minimal llms.txt (UX-08 item 6 / UX-25). */
export function GET(): Response {
  const body = [
    '# AidJobs',
    '',
    '> Open NGO, humanitarian and development jobs, read from employers’ own career sites.',
    '',
    `Home: ${SITE_URL}/`,
    `Sitemap: ${SITE_URL}/sitemap.xml`,
    '',
    '## Landings',
    '',
    'Indexed category pages (organisation, country, hub, sector, function, role) appear in the sitemap when they have enough open jobs.',
    'Individual job pages use /jobs/{slug}-{id} and include JobPosting structured data when the role is open.',
    '',
  ].join('\n');

  return new Response(body, {
    headers: {
      'Content-Type': 'text/plain; charset=utf-8',
      'Cache-Control': 'public, s-maxage=3600, stale-while-revalidate=86400',
    },
  });
}
