import { SITE_URL } from '@/lib/site/siteUrl';

export const revalidate = 3600;

/** llms.txt — honest jobs-directory entity for AI citations (US SEO plan). */
export function GET(): Response {
  const base = SITE_URL.replace(/\/$/, '');
  const body = [
    '# AidJobs',
    '',
    '> AidJobs is a mission-sector jobs directory. It lists open nonprofit, charity, foundation, NGO, and UN roles read from employers’ own career sites, with deadlines and a link to apply on the employer site.',
    '',
    'Primary focus: nonprofit and charity careers in the United States, with UN and international development as a parallel track.',
    '',
    `Home: ${base}/`,
    `About: ${base}/about`,
    `Privacy: ${base}/privacy`,
    `Sitemap: ${base}/sitemap.xml`,
    '',
    '## Key landings',
    '',
    `- US nonprofit hub: ${base}/hubs/nonprofit`,
    `- UN hub: ${base}/hubs/un`,
    `- United States: ${base}/country/us`,
    '- US state pages: /state/{postal-code} when enough open roles encode a state (for example /state/ca)',
    '',
    '## Landings',
    '',
    'Indexed category pages (organisation, country, hub, state, sector, function, role) appear in the sitemap when they have enough open jobs.',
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
